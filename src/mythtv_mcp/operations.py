"""Narrow operations with process-local, expiring, single-use confirmation tokens.

No backend compare-and-swap exists: stale checks reduce, not eliminate, races.
"""

import asyncio
import re
import secrets
import time
from copy import deepcopy
from datetime import UTC, datetime

from .validation import BackendError, boolean, integer, obj, text, utc

TOKEN_TTL = 300
MAX_PREVIEWS = 128
POLICY_BOOL = "NewEpisOnly AutoExpire MaxNewest AutoCommflag AutoTranscode AutoMetaLookup AutoUserJob1 AutoUserJob2 AutoUserJob3 AutoUserJob4".split()
POLICY_UINT = "PreferredInput Filter MaxEpisodes Transcoder".split()
POLICY_INT = "RecPriority StartOffset EndOffset".split()
POLICY_TEXT = (
    "DupMethod DupIn RecProfile RecGroup StorageGroup PlayGroup AutoExtend".split()
)
PROGRAM_TEXT = "Title SubTitle Description Category SeriesId ProgramId Inetref".split()
CHANNEL_FIELDS = frozenset(
    "ChanId ChanNum CallSign ChannelName Icon XMLTVID MplexId SourceId ServiceId ATSCMajorChan ATSCMinorChan UseEIT Visible ExtendedVisible FrequencyId Format DefaultAuth ServiceType RecPriority TimeOffset CommMethod".split()
)


def aware_time(value):
    if type(value) is not str or len(value) > 40 or "T" not in value:
        raise ValueError("Expected an ISO datetime with timezone")
    try:
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is None or parsed.microsecond:
            raise ValueError
        return parsed.astimezone(UTC).isoformat().replace("+00:00", "Z")
    except ValueError:
        raise ValueError(
            "Expected an ISO datetime with timezone and whole seconds"
        ) from None


def signed(value):
    if type(value) is str and re.fullmatch(r"-?[0-9]{1,10}", value):
        value = int(value)
    if type(value) is not int or not -(2**31) <= value < 2**31:
        raise BackendError("Invalid backend response")
    return value


def policy(raw):
    result = {k: boolean(raw.get(k)) for k in POLICY_BOOL}
    result.update({k: integer(raw.get(k)) for k in POLICY_UINT})
    result.update({k: signed(raw.get(k)) for k in POLICY_INT})
    result.update({k: text(raw.get(k)) for k in POLICY_TEXT})
    if any(not result[k] for k in POLICY_TEXT):
        raise BackendError("Unsupported recording template")
    enums = {
        "DupMethod": {
            "None",
            "Subtitle",
            "Description",
            "Subtitle and Description",
            "Subtitle then Description",
        },
        "DupIn": {
            "All Recordings",
            "Current Recordings",
            "Previous Recordings",
            "New Episodes Only",
        },
        "AutoExtend": {"None", "ESPN", "MLB"},
    }
    if any(result[k] not in values for k, values in enums.items()):
        raise BackendError("Unsupported recording template enums")
    return result


def positive_id(value):
    if type(value) is not int or not 1 <= value <= 2**31 - 1:
        raise ValueError("Expected a positive 32-bit ID")
    return value


def edit_text(value, *, icon=False):
    if (
        type(value) is not str
        or len(value) > 1024
        or any(ord(c) < 32 or ord(c) == 127 for c in value)
    ):
        raise ValueError("Invalid channel value")
    if icon and value and ("://" in value or "\\" in value or ".." in value.split("/")):
        raise ValueError("Icon must be a backend-local path, not a URL or traversal")
    return value


def channel_summary(channel):
    return {
        "channel_id": integer(channel.get("ChanId")),
        "channel_number": text(channel.get("ChanNum")),
        "channel_name": text(channel.get("ChannelName")),
        "callsign": text(channel.get("CallSign")),
        "icon": text(channel.get("Icon")),
        "xmltvid": text(channel.get("XMLTVID")),
    }


class Operations:
    def init_operations(self):
        self._previews = {}
        self._write_lock = asyncio.Lock()

    def require_writes(self):
        if not self.enable_writes:
            raise ValueError("Writes are disabled")

    async def supported_writes(self):
        self.require_writes()
        payload = obj(await self.request("/Myth/GetBackendInfo", {}))
        version = text(obj(obj(payload.get("BackendInfo")).get("Build")).get("Version"))
        # Known partial-update servicesv2 implementations, not older full replacements.
        if not re.fullmatch(r"v?(35|36)\.\d+(?:[-.][A-Za-z0-9+~._-]+)?", version):
            raise BackendError(
                "Unsupported backend write version; requires MythTV 35 or 36"
            )

    def remember(self, kind, payload, snapshot, preview):
        now = time.monotonic()
        self._previews = {k: v for k, v in self._previews.items() if v[0] > now}
        if len(self._previews) >= MAX_PREVIEWS:
            raise ValueError("Too many pending previews; wait for expiry")
        token = secrets.token_urlsafe(32)
        self._previews[token] = (
            now + TOKEN_TTL,
            kind,
            deepcopy(payload),
            deepcopy(snapshot),
        )
        return {**preview, "confirmation_token": token, "expires_in_seconds": TOKEN_TTL}

    def consume(self, token, kind):
        self.require_writes()
        if type(token) is not str or not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
            raise ValueError("Invalid confirmation token")
        entry = self._previews.pop(token, None)
        if entry is None or entry[0] <= time.monotonic() or entry[1] != kind:
            raise ValueError("Invalid, expired, used or wrong-scope confirmation token")
        return entry[2], entry[3]

    async def channel_snapshot(self, channel_id):
        positive_id(channel_id)
        raw = obj(
            obj(
                await self.request("/Channel/GetChannelInfo", {"ChanID": channel_id})
            ).get("ChannelInfo")
        )
        if not CHANNEL_FIELDS <= raw.keys() or len(raw) > 128:
            raise BackendError("Unsupported channel schema")
        # Retain every returned field for stale/preservation checks, but never expose raw state.
        for key, value in raw.items():
            text(key)
            # V2ChannelInfo declares Programs even on channel-only detail reads.
            if key == "Programs" and value == []:
                continue
            if type(value) not in (str, bool, int) or (
                isinstance(value, str) and len(value) > 4096
            ):
                raise BackendError("Unsupported channel schema")
        if integer(raw["ChanId"]) != channel_id:
            raise BackendError("Channel identity mismatch")
        channel_summary(raw)
        return raw

    async def get_channel(self, channel_id):
        return channel_summary(await self.channel_snapshot(channel_id))

    async def prepare_channel_edit(self, channel_id, *, icon=None, xmltvid=None):
        self.require_writes()
        positive_id(channel_id)
        changes = {}
        for key, value in (("Icon", icon), ("XMLTVID", xmltvid)):
            if value is not None:
                changes[key] = edit_text(value, icon=key == "Icon")
        if not changes:
            raise ValueError("Supply icon or xmltvid; empty string explicitly clears")
        await self.supported_writes()
        before = await self.channel_snapshot(channel_id)
        changes = {k: v for k, v in changes.items() if v != before[k]}
        if not changes:
            raise ValueError("No channel changes requested")
        return self.remember(
            "channel",
            {"ChannelID": channel_id, **changes},
            before,
            {
                "channel": channel_summary(before),
                "changes": {
                    k: {"before": before[k], "after": v} for k, v in changes.items()
                },
            },
        )

    async def post_once(self, path, payload):
        try:
            return await self.request(path, payload, method="POST")
        except BackendError:
            raise BackendError(
                "Write outcome unknown; inspect backend state before preparing again. No retry was made."
            ) from None

    async def apply_channel_edit(self, confirmation_token):
        payload, before = self.consume(confirmation_token, "channel")
        async with self._write_lock:
            await self.supported_writes()
            if await self.channel_snapshot(payload["ChannelID"]) != before:
                raise BackendError("Preview is stale; prepare again")
            response = await self.post_once("/Channel/UpdateDBChannel", payload)
            try:
                accepted = boolean(obj(response).get("bool"))
            except BackendError:
                raise BackendError(
                    "Write outcome unknown; invalid write response. Do not retry blindly."
                ) from None
            if not accepted:
                raise BackendError(
                    "Backend rejected channel edit; inspect state before retrying"
                )
            try:
                actual = await self.channel_snapshot(payload["ChannelID"])
                expected = {
                    **before,
                    **{k: v for k, v in payload.items() if k != "ChannelID"},
                }
                # IconURL is derived by the backend from Icon, not an editable field.
                if {k: v for k, v in actual.items() if k != "IconURL"} != {
                    k: v for k, v in expected.items() if k != "IconURL"
                }:
                    raise BackendError("Mismatch")
            except BackendError:
                raise BackendError(
                    "Channel write verification failed; change may have occurred. Inspect state; no retry was made."
                ) from None
            return {"verified": True, "channel": channel_summary(actual)}

    async def programme(self, channel_id, start_time):
        positive_id(channel_id)
        start_time = aware_time(start_time)
        raw = obj(
            obj(
                await self.request(
                    "/Guide/GetProgramDetails",
                    {"ChanId": channel_id, "StartTime": start_time},
                )
            ).get("Program")
        )
        if (
            integer(obj(raw.get("Channel")).get("ChanId")) != channel_id
            or utc(raw.get("StartTime")) != start_time
        ):
            raise BackendError("Programme must match exact channel and start time")
        end = utc(raw.get("EndTime"))
        if end is None or datetime.fromisoformat(end) <= datetime.fromisoformat(
            start_time
        ):
            raise BackendError("Invalid programme window")
        return raw

    async def schedule_payload(self, channel_id, start_time):
        programme = await self.programme(channel_id, start_time)
        start = utc(programme["StartTime"])
        if datetime.fromisoformat(start) <= datetime.now(UTC):
            raise ValueError("Only future EPG programmes can be scheduled")
        existing = obj(
            obj(
                await self.request(
                    "/Dvr/GetRecordSchedule",
                    {"ChanId": channel_id, "StartTime": start, "MakeOverride": "false"},
                )
            ).get("RecRule")
        )
        if integer(existing.get("Id")) != 0:
            raise BackendError(
                "Programme already has a recording rule; this tool cannot override it"
            )
        template = obj(
            obj(
                await self.request("/Dvr/GetRecordSchedule", {"Template": "Default"})
            ).get("RecRule")
        )
        result = policy(template)
        for key in PROGRAM_TEXT:
            result["Subtitle" if key == "SubTitle" else key] = text(programme.get(key))
        result.update({k: integer(programme.get(k)) for k in ("Season", "Episode")})
        result.update(
            {
                "ChanId": channel_id,
                "Station": text(obj(programme.get("Channel")).get("CallSign")),
                "StartTime": start,
                "EndTime": utc(programme["EndTime"]),
                "Type": "Single Record",
                "SearchType": "None",
                "Inactive": False,
                "ParentId": 0,
                "FindDay": 0,
                "FindTime": "00:00:00",
                "LastRecorded": "",
            }
        )
        if not result["Title"] or not result["Station"]:
            raise BackendError("Unsupported programme identity")
        return result

    async def prepare_recording(self, channel_id, start_time):
        self.require_writes()
        positive_id(channel_id)
        start_time = aware_time(start_time)
        await self.supported_writes()
        payload = await self.schedule_payload(channel_id, start_time)
        return self.remember(
            "recording",
            payload,
            None,
            {
                "rule": deepcopy(payload),
                "warning": "Creates one recording rule, not a guarantee of recording. Default template policy, padding and jobs apply.",
            },
        )

    async def rule_details(self, record_rule_id):
        positive_id(record_rule_id)
        raw = obj(
            obj(
                await self.request(
                    "/Dvr/GetRecordSchedule", {"RecordId": record_rule_id}
                )
            ).get("RecRule")
        )
        if integer(raw.get("Id")) != record_rule_id:
            raise BackendError("Recording rule identity mismatch")
        result = policy(raw)
        for key in PROGRAM_TEXT:
            result["Subtitle" if key == "SubTitle" else key] = text(raw.get(key))
        result.update(
            {
                k: integer(raw.get(k))
                for k in ("Season", "Episode", "ChanId", "ParentId", "FindDay")
            }
        )
        result.update({k: text(raw.get(k)) for k in ("Type", "SearchType", "FindTime")})
        result.update({k: utc(raw.get(k)) for k in ("StartTime", "EndTime")})
        result.update(
            {
                "Station": text(raw.get("CallSign")),
                "Inactive": boolean(raw.get("Inactive")),
                "LastRecorded": utc(raw.get("LastRecorded")) or "",
            }
        )
        return result

    async def get_recording_rule(self, record_rule_id):
        return {
            "record_rule_id": record_rule_id,
            **await self.rule_details(record_rule_id),
        }

    async def apply_recording(self, confirmation_token):
        payload, _ = self.consume(confirmation_token, "recording")
        async with self._write_lock:
            await self.supported_writes()
            if (
                await self.schedule_payload(payload["ChanId"], payload["StartTime"])
                != payload
            ):
                raise BackendError("Preview is stale; prepare again")
            wire = {
                k: str(v).lower() if type(v) is bool else v for k, v in payload.items()
            }
            response = await self.post_once("/Dvr/AddRecordSchedule", wire)
            try:
                record_rule_id = integer(obj(response).get("int"))
                if not record_rule_id:
                    raise BackendError("Invalid rule ID")
            except BackendError:
                raise BackendError(
                    "Write outcome unknown; no valid rule ID returned. Inspect recording rules; do not retry blindly."
                ) from None
            try:
                actual = await self.rule_details(record_rule_id)
                if actual != payload:
                    raise BackendError("Mismatch")
            except BackendError:
                raise BackendError(
                    f"Recording rule {record_rule_id} write verification failed; it may exist. Inspect this rule; no retry was made."
                ) from None
            return {
                "verified": True,
                "rule": {"record_rule_id": record_rule_id, **actual},
            }
