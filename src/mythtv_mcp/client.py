"""Fixed-destination Services API client, read-only unless explicitly enabled."""

import asyncio
import json
import re
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit
from xml.etree.ElementTree import ParseError

import httpx
from defusedxml.common import DefusedXmlException
from defusedxml.ElementTree import fromstring

from .operations import Operations, aware_time, channel_summary, positive_id
from .validation import (
    BackendError,
    array,
    boolean,
    guide_candidate,
    integer,
    obj,
    page,
    program,
    raw_status,
    rule,
)

MAX_RESPONSE_BYTES = 2 * 1024 * 1024
ALLOWED_PATHS = frozenset(
    "/Dvr/" + name
    for name in (
        "GetRecordedList",
        "GetRecorded",
        "GetUpcomingList",
        "GetConflictList",
        "GetExpiringList",
        "GetRecordScheduleList",
        "GetEncoderList",
    )
) | frozenset(
    {
        "/Myth/GetBackendInfo",
        "/Channel/GetChannelInfo",
        "/Channel/GetChannelInfoList",
        "/Guide/GetProgramList",
        "/Guide/GetProgramDetails",
        "/Dvr/GetRecordSchedule",
    }
)


def pagination(start, count):
    if (
        type(start) is not int
        or type(count) is not int
        or not 0 <= start <= 1_000_000
        or not 1 <= count <= 100
    ):
        raise ValueError("Invalid pagination: start_index 0..1000000, count 1..100")


class Backend(Operations):
    def __init__(
        self, url: str, token: str | None = None, *, transport=None, enable_writes=False
    ):
        if type(enable_writes) is not bool:
            raise ValueError("Invalid writes configuration")
        self.enable_writes = enable_writes
        self.init_operations()
        try:
            parts = urlsplit(url)
            if (
                parts.scheme not in ("http", "https")
                or not parts.hostname
                or parts.username is not None
                or parts.password is not None
                or parts.path not in ("", "/")
                or parts.query
                or parts.fragment
                or any(ord(c) < 33 for c in url)
            ):
                raise ValueError
            _ = parts.port
            if token is not None and (
                not token or any(ord(c) < 33 or ord(c) > 126 for c in token)
            ):
                raise ValueError
        except (ValueError, TypeError):
            raise ValueError("Invalid backend configuration") from None
        self.url = url.rstrip("/")
        self.transport = transport
        self.headers = {"Accept": "application/json"}
        if token:
            self.headers["Authorization"] = token

    async def request(self, path: str, params: dict, *, method="GET"):
        if method == "POST" and not self.enable_writes:
            raise ValueError("Writes are disabled")
        allowed = (
            ALLOWED_PATHS
            | {
                "/Dvr/wsdl",
                "/Guide/wsdl",
                "/Myth/wsdl",
            }
            if method == "GET"
            else {
                "/Channel/UpdateDBChannel",
                "/Dvr/AddRecordSchedule",
                "/Dvr/EnableRecordSchedule",
                "/Dvr/DisableRecordSchedule",
            }
        )
        if method not in {"GET", "POST"} or path not in allowed:
            raise ValueError("Endpoint not allowed")
        try:
            async with (
                asyncio.timeout(15),
                httpx.AsyncClient(
                    transport=self.transport,
                    timeout=httpx.Timeout(10, connect=5),
                    follow_redirects=False,
                    trust_env=False,
                ) as session,
            ):
                async with session.stream(
                    method,
                    self.url + path,
                    headers=self.headers,
                    **({"params": params} if method == "GET" else {"data": params}),
                ) as response:
                    if response.status_code != 200:
                        raise BackendError(
                            f"Backend returned HTTP {response.status_code}"
                        )
                    body = bytearray()
                    async for chunk in response.aiter_bytes():
                        if len(body) + len(chunk) > MAX_RESPONSE_BYTES:
                            raise BackendError("Backend response too large")
                        body.extend(chunk)
                    return bytes(body) if path.endswith("/wsdl") else json.loads(body)
        except (httpx.HTTPError, TimeoutError):
            raise BackendError("Backend request failed") from None
        except (ValueError, RecursionError):
            raise BackendError("Invalid backend response") from None

    async def capabilities(self):
        services = {}
        ns = "{http://schemas.xmlsoap.org/wsdl/}"
        for service in ("Dvr", "Guide", "Myth"):
            body = await self.request(f"/{service}/wsdl", {})
            try:
                root = fromstring(
                    body, forbid_dtd=True, forbid_entities=True, forbid_external=True
                )
                if root.tag != ns + "definitions":
                    raise ValueError
                names = {
                    node.get("name", "")
                    for node in root.findall(f"{ns}portType/{ns}operation")
                }
                if len(names) > 512 or any(
                    not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,127}", name)
                    for name in names
                ):
                    raise ValueError
            except (ParseError, DefusedXmlException, ValueError):
                raise BackendError("Invalid backend response") from None
            services[service] = {
                "operations": sorted(names),
                "enabled_read_methods": sorted(
                    name for name in names if f"/{service}/{name}" in ALLOWED_PATHS
                ),
            }
        return {"services": services}

    async def list_rules(self, start_index: int = 0, count: int = 20):
        pagination(start_index, count)
        payload = await self.request(
            "/Dvr/GetRecordScheduleList", {"StartIndex": start_index, "Count": count}
        )
        return page(payload, "RecRuleList", "RecRules", rule, start_index, count)

    async def list_channels(self, start_index=0, count=20):
        pagination(start_index, count)
        payload = await self.request(
            "/Channel/GetChannelInfoList",
            {
                "StartIndex": start_index,
                "Count": count,
                "Details": "true",
                "OnlyVisible": "false",
                "GroupByCallsign": "false",
                "OnlyTunable": "false",
                "OrderByName": "false",
            },
        )
        return page(
            payload,
            "ChannelInfoList",
            "ChannelInfos",
            channel_summary,
            start_index,
            count,
        )

    async def get_guide_programme(self, channel_id, start_time):
        return program(await self.programme(channel_id, start_time))

    async def list_guide_programmes(
        self, channel_id, start_time, end_time, start_index=0, count=20
    ):
        positive_id(channel_id)
        pagination(start_index, count)
        start_time, end_time = aware_time(start_time), aware_time(end_time)
        duration = (
            datetime.fromisoformat(end_time) - datetime.fromisoformat(start_time)
        ).total_seconds()
        if not 0 < duration <= 14 * 86400:
            raise ValueError("Guide window must be positive and at most 14 days")
        payload = await self.request(
            "/Guide/GetProgramList",
            {
                "ChanId": channel_id,
                "StartTime": start_time,
                "EndTime": end_time,
                "StartIndex": start_index,
                "Count": count,
                "Details": "true",
                "WithInvisible": "true",
                "OnlyNew": "false",
                "Descending": "false",
                "Sort": "starttime",
            },
        )
        return page(payload, "ProgramList", "Programs", program, start_index, count)

    async def search_guide_programmes(
        self,
        title,
        *,
        match="exact",
        hd_only=False,
        horizon_days=14,
        window_start=None,
        start_index=0,
        count=20,
    ):
        """One server-filtered page; local matches never change backend offsets."""
        pagination(start_index, count)
        if (
            type(title) is not str
            or not title.strip()
            or len(title) > 256
            or any(ord(c) < 32 or ord(c) == 127 for c in title)
        ):
            raise ValueError("Title must be 1..256 characters without controls")
        if match not in {"exact", "partial"} or type(hd_only) is not bool:
            raise ValueError("Invalid title matching or HD option")
        if type(horizon_days) is not int or not 1 <= horizon_days <= 14:
            raise ValueError("horizon_days must be 1..14")
        now = datetime.now(UTC).replace(microsecond=0)
        anchor = (
            datetime.fromisoformat(aware_time(window_start))
            if window_start is not None
            else now
        )
        if not now - timedelta(days=14) <= anchor <= now:
            raise ValueError(
                "window_start must be a recent search anchor, not a future date"
            )
        end = anchor + timedelta(days=horizon_days)
        # Stock SQL LIKE wraps TitleFilter in %. Escape literal SQL wildcards.
        escaped = title.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        start_text = anchor.isoformat().replace("+00:00", "Z")
        end_text = end.isoformat().replace("+00:00", "Z")
        payload = await self.request(
            "/Guide/GetProgramList",
            {
                "ChanId": 0,
                "TitleFilter": escaped,
                "StartTime": start_text,
                "EndTime": end_text,
                "StartIndex": start_index,
                "Count": count,
                "Details": "true",
                "WithInvisible": "true",
                "OnlyNew": "false",
                "Descending": "false",
                "Sort": "starttime",
                "GroupBy": "None",
            },
        )
        result = page(
            payload, "ProgramList", "Programs", guide_candidate, start_index, count
        )
        result["backend_total_available"] = result.pop("total_available")
        result["scanned_count"] = result["count"]
        query = title.casefold()
        result["items"] = [
            p
            for p in result["items"]
            if (
                p["title"].casefold() == query
                if match == "exact"
                else query in p["title"].casefold()
            )
            and now < datetime.fromisoformat(p["start_time"]) <= end
            and (not hd_only or p["hd"] is True)
        ]
        result["count"] = len(result["items"])
        result.update(
            {
                "window_start": start_text,
                "window_end": end_text,
                "match": match,
                "hd_only": hd_only,
            }
        )
        return result

    async def tuners(self):
        payload = await self.request("/Dvr/GetEncoderList", {})
        encoders = array(obj(obj(payload).get("EncoderList")).get("Encoders"), 100)
        items = []
        for value in encoders:
            e = obj(value)
            recording = obj(e.get("Recording") or {})
            items.append(
                {
                    "id": integer(e.get("Id")),
                    "state": raw_status(e.get("State")),
                    "connected": boolean(e.get("Connected")),
                    "recording": program(recording) if recording.get("Title") else None,
                }
            )
        return {"items": items}

    async def get_recording(self, recorded_id: int):
        if type(recorded_id) is not int or not 1 <= recorded_id <= 2**31 - 1:
            raise ValueError("Invalid recorded_id")
        payload = await self.request("/Dvr/GetRecorded", {"RecordedId": recorded_id})
        return program(obj(payload).get("Program"))

    async def list_programs(self, kind: str, start_index: int = 0, count: int = 20):
        pagination(start_index, count)
        methods = {
            "recordings": "GetRecordedList",
            "upcoming": "GetUpcomingList",
            "conflicts": "GetConflictList",
            "expiring": "GetExpiringList",
        }
        params = {"StartIndex": start_index, "Count": count}
        if kind == "recordings":
            params["Descending"] = "true"
        if kind == "upcoming":
            params["ShowAll"] = "false"
        payload = await self.request("/Dvr/" + methods[kind], params)
        return page(payload, "ProgramList", "Programs", program, start_index, count)
