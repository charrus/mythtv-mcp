"""Synthetic write fixtures: never connect to a household backend."""

from copy import deepcopy
from urllib.parse import parse_qs

import httpx
import pytest

from mythtv_mcp.client import Backend
from mythtv_mcp.server import create_server
from mythtv_mcp.validation import BackendError

CHANNEL = {
    "ChanId": "1001",
    "ChanNum": "1",
    "CallSign": "SYN",
    "ChannelName": "Synthetic TV",
    "Icon": "old.png",
    "IconURL": "/Guide/GetChannelIcon?FileName=old.png",
    "XMLTVID": "old.example",
    "MplexId": "3",
    "SourceId": "1",
    "ServiceId": "4",
    "ATSCMajorChan": "0",
    "ATSCMinorChan": "0",
    "UseEIT": "true",
    "Visible": "true",
    "ExtendedVisible": "Visible",
    "FrequencyId": "",
    "Format": "Default",
    "DefaultAuth": "",
    "ServiceType": "1",
    "RecPriority": "-1",
    "TimeOffset": "2",
    "CommMethod": "-2",
    "FineTune": "9",
    "ChanFilters": "keep",
    "ChannelGroups": "1,2",
    "Inputs": "1",
    "InputId": "0",
    "CommFree": "true",
    "Programs": [],
}

PROGRAMME = {
    "Title": "Synthetic Future",
    "SubTitle": "Episode",
    "Description": "Synthetic description",
    "Category": "Education",
    "SeriesId": "S1",
    "ProgramId": "P1",
    "Season": "1",
    "Episode": "2",
    "Inetref": "",
    "StartTime": "2099-01-01T20:00:00Z",
    "EndTime": "2099-01-01T21:00:00Z",
    "Channel": {"ChanId": "1001", "CallSign": "SYN", "ChannelName": "Synthetic TV"},
}
TEMPLATE = {
    "Id": "0",
    "Title": "Default",
    "Type": "Recording Template",
    "Inactive": "false",
    "RecPriority": "-2",
    "PreferredInput": "0",
    "StartOffset": "2",
    "EndOffset": "3",
    "DupMethod": "Subtitle and Description",
    "DupIn": "All Recordings",
    "NewEpisOnly": "false",
    "Filter": "0",
    "RecProfile": "Default",
    "RecGroup": "Default",
    "StorageGroup": "Default",
    "PlayGroup": "Default",
    "AutoExpire": "true",
    "MaxEpisodes": "0",
    "MaxNewest": "false",
    "AutoCommflag": "true",
    "AutoTranscode": "false",
    "AutoMetaLookup": "true",
    "AutoUserJob1": "false",
    "AutoUserJob2": "false",
    "AutoUserJob3": "false",
    "AutoUserJob4": "false",
    "Transcoder": "0",
    "AutoExtend": "None",
}


class Synthetic:
    def __init__(self):
        self.channel = deepcopy(CHANNEL)
        self.posts = []
        self.version = "v35.0-10-synthetic"
        self.failure = None
        self.programme = deepcopy(PROGRAMME)
        self.template = deepcopy(TEMPLATE)
        self.created = None

    def handle(self, request):
        path = request.url.path
        if path == "/Guide/GetProgramDetails":
            return httpx.Response(200, json={"Program": self.programme})
        if path == "/Dvr/GetRecordSchedule":
            if "Template" in request.url.params:
                result = self.template
            elif "RecordId" in request.url.params:
                if self.failure == "verify_read":
                    return httpx.Response(500, text="PRIVATE")
                result = self.created or {}
            else:
                result = self.created or {"Id": "0"}
            return httpx.Response(200, json={"RecRule": result})
        if path == "/Myth/GetBackendInfo":
            return httpx.Response(
                200, json={"BackendInfo": {"Build": {"Version": self.version}}}
            )
        if request.method == "POST":
            payload = {
                k: v[0]
                for k, v in parse_qs(
                    request.content.decode(), keep_blank_values=True
                ).items()
            }
            self.posts.append(payload)
            if self.failure == "timeout":
                raise httpx.ReadTimeout("PRIVATE", request=request)
            if self.failure == "api":
                return httpx.Response(500, text="PRIVATE")
            if self.failure == "false":
                return httpx.Response(200, json={"bool": "false"})
            if path == "/Dvr/AddRecordSchedule":
                self.created = {
                    **payload,
                    "Id": "77",
                    "SubTitle": payload["Subtitle"],
                    "CallSign": payload["Station"],
                }
                self.created.pop("Subtitle")
                self.created.pop("Station")
                if self.failure == "verify":
                    self.created["StartOffset"] = "0"
                return httpx.Response(200, json={"int": "77"})
            if self.failure != "verify":
                self.channel.update(
                    {k: v for k, v in payload.items() if k != "ChannelID"}
                )
                self.channel["IconURL"] = (
                    "/Guide/GetChannelIcon?FileName=" + self.channel["Icon"]
                )
            return httpx.Response(200, json={"bool": "true"})
        assert path == "/Channel/GetChannelInfo"
        return httpx.Response(200, json={"ChannelInfo": deepcopy(self.channel)})

    def client(self, **kwargs):
        return Backend(
            "http://synthetic.invalid",
            enable_writes=True,
            transport=httpx.MockTransport(self.handle),
            **kwargs,
        )


async def test_channel_prepare_apply_preserves_omitted_fields():
    fixture = Synthetic()
    api = fixture.client()
    preview = await api.prepare_channel_edit(1001, xmltvid="new.example")
    assert not fixture.posts
    assert preview["changes"] == {
        "XMLTVID": {"before": "old.example", "after": "new.example"}
    }
    result = await api.apply_channel_edit(preview["confirmation_token"])
    assert result["verified"] is True
    assert result["channel"]["xmltvid"] == "new.example"
    assert fixture.posts == [{"ChannelID": "1001", "XMLTVID": "new.example"}]
    assert fixture.channel == {**CHANNEL, "XMLTVID": "new.example"}
    with pytest.raises(ValueError, match="token"):
        await api.apply_channel_edit(preview["confirmation_token"])
    preview = await api.prepare_channel_edit(1001, icon="")
    assert (await api.apply_channel_edit(preview["confirmation_token"]))["channel"][
        "icon"
    ] == ""


@pytest.mark.parametrize("failure", ["timeout", "api", "false", "verify"])
async def test_channel_failed_write_never_retries(failure):
    fixture = Synthetic()
    api = fixture.client()
    preview = await api.prepare_channel_edit(1001, icon="new.png")
    fixture.failure = failure
    with pytest.raises(BackendError, match="unknown|rejected|verification") as error:
        await api.apply_channel_edit(preview["confirmation_token"])
    assert "PRIVATE" not in str(error.value)
    with pytest.raises(ValueError):
        await api.apply_channel_edit(preview["confirmation_token"])
    assert len(fixture.posts) == 1


async def test_stale_and_unsupported_channels_refused():
    fixture = Synthetic()
    api = fixture.client()
    p = await api.prepare_channel_edit(1001, icon="new.png")
    fixture.channel["FineTune"] = "8"
    with pytest.raises(BackendError, match="stale"):
        await api.apply_channel_edit(p["confirmation_token"])
    fixture.version = "v33.1"
    with pytest.raises(BackendError, match="Unsupported"):
        await api.prepare_channel_edit(1001, icon="new.png")
    fixture.version = "v35.0"
    del fixture.channel["Icon"]
    with pytest.raises(BackendError):
        await api.prepare_channel_edit(1001, xmltvid="new.example")
    assert not fixture.posts


async def test_writes_require_explicit_operator_opt_in():
    api = Backend("http://synthetic.invalid")
    assert api.enable_writes is False
    assert not any(
        "prepare" in t.name or "apply" in t.name
        for t in await create_server(api).list_tools()
    )
    with pytest.raises(ValueError, match="disabled"):
        await api.request(
            "/Channel/UpdateDBChannel",
            {"ChannelID": 1001, "Icon": "x.png"},
            method="POST",
        )
    for invalid in ("true", 1, None):
        with pytest.raises(ValueError):
            Backend("http://synthetic.invalid", enable_writes=invalid)
    enabled = Backend("http://synthetic.invalid", enable_writes=True)
    with pytest.raises(ValueError, match="Endpoint"):
        await enabled.request("/Dvr/DeleteRecording", {}, method="POST")
    with pytest.raises(ValueError, match="Endpoint"):
        await enabled.request("/Channel/UpdateDBChannel", {})


async def test_schedule_single_exact_programme_with_template_defaults():
    fixture = Synthetic()
    api = fixture.client()
    preview = await api.prepare_recording(1001, "2099-01-01T21:00:00+01:00")
    assert not fixture.posts
    assert preview["rule"]["Type"] == "Single Record"
    assert preview["rule"]["StartOffset"] == 2
    assert preview["rule"]["AutoExpire"] is True
    result = await api.apply_recording(preview["confirmation_token"])
    assert result["verified"] is True
    assert result["rule"]["record_rule_id"] == 77
    assert fixture.posts[0]["StartTime"] == PROGRAMME["StartTime"]
    assert fixture.posts[0]["ChanId"] == "1001"
    assert fixture.posts[0]["Station"] == "SYN"
    assert fixture.posts[0]["RecPriority"] == "-2"
    with pytest.raises(ValueError):
        await api.apply_recording(preview["confirmation_token"])
    with pytest.raises(BackendError, match="already"):
        await api.prepare_recording(1001, PROGRAMME["StartTime"])
    assert len(fixture.posts) == 1


@pytest.mark.parametrize(
    "failure", ["timeout", "api", "false", "verify", "verify_read"]
)
async def test_schedule_failure_consumes_token(failure):
    fixture = Synthetic()
    api = fixture.client()
    p = await api.prepare_recording(1001, PROGRAMME["StartTime"])
    fixture.failure = failure
    with pytest.raises(BackendError, match="unknown|verification"):
        await api.apply_recording(p["confirmation_token"])
    with pytest.raises(ValueError):
        await api.apply_recording(p["confirmation_token"])
    assert len(fixture.posts) == 1


async def test_schedule_exact_match_and_stale_template():
    fixture = Synthetic()
    api = fixture.client()
    with pytest.raises(BackendError, match="exact"):
        await api.prepare_recording(1002, PROGRAMME["StartTime"])
    with pytest.raises(BackendError, match="exact"):
        await api.prepare_recording(1001, "2099-01-01T20:01:00Z")
    p = await api.prepare_recording(1001, PROGRAMME["StartTime"])
    fixture.template["EndOffset"] = "4"
    with pytest.raises(BackendError, match="stale"):
        await api.apply_recording(p["confirmation_token"])
    del fixture.template["AutoExpire"]
    with pytest.raises(BackendError):
        await api.prepare_recording(1001, PROGRAMME["StartTime"])
    assert not fixture.posts
