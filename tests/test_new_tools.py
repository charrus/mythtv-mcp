"""Synthetic discovery/read tests for the new tool surface."""

import httpx
import pytest
from test_writes import CHANNEL, PROGRAMME, Synthetic

from mythtv_mcp.client import Backend
from mythtv_mcp.server import create_server

READS = {
    "list_channels",
    "get_channel",
    "list_guide_programmes",
    "search_guide_programmes",
    "get_guide_programme",
    "get_recording_rule",
}
WRITES = {
    "prepare_recording",
    "apply_recording",
    "prepare_recording_rule_activation",
    "apply_recording_rule_activation",
    "prepare_channel_edit",
    "apply_channel_edit",
}


async def test_discovery_gates_and_annotations():
    default = {
        t.name: t
        for t in await create_server(Backend("http://synthetic.invalid")).list_tools()
    }
    enabled = {
        t.name: t for t in await create_server(Synthetic().client()).list_tools()
    }
    assert READS <= default.keys()
    assert not WRITES & default.keys()
    assert WRITES <= enabled.keys()
    for name in WRITES:
        tool = enabled[name]
        assert not tool.annotations.idempotentHint
        assert tool.annotations.readOnlyHint == name.startswith("prepare_")
        assert tool.annotations.destructiveHint == (name == "apply_channel_edit")
        assert tool.inputSchema["additionalProperties"] is False


async def test_channel_and_guide_pages():
    def handle(request):
        params = dict(request.url.params)
        assert params["Count"] == "2"
        assert params["StartIndex"] == "0"
        if request.url.path == "/Channel/GetChannelInfoList":
            assert params["Details"] == "true"
            return httpx.Response(
                200,
                json={
                    "ChannelInfoList": {
                        "ChannelInfos": [CHANNEL],
                        "TotalAvailable": "3",
                    }
                },
            )
        assert request.url.path == "/Guide/GetProgramList"
        assert params["ChanId"] == "1001"
        assert params["StartTime"] == "2099-01-01T00:00:00Z"
        return httpx.Response(
            200, json={"ProgramList": {"Programs": [PROGRAMME], "TotalAvailable": "1"}}
        )

    api = Backend("http://synthetic.invalid", transport=httpx.MockTransport(handle))
    assert (await api.list_channels(count=2))["next_start_index"] == 1
    result = await api.list_guide_programmes(
        1001, "2099-01-01T00:00:00Z", "2099-01-02T00:00:00Z", count=2
    )
    assert result["items"][0]["channel_id"] == 1001
    assert result["next_start_index"] is None
    assert (
        await Synthetic().client().get_guide_programme(1001, PROGRAMME["StartTime"])
    )["title"] == PROGRAMME["Title"]


@pytest.mark.parametrize("value", ["", "TRUE", "1", "yes", "false", " true", None])
def test_environment_is_opt_in_only(value):
    from mythtv_mcp.server import writes_enabled

    assert writes_enabled(value) is False
    assert writes_enabled("true") is True
