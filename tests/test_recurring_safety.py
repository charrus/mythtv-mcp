"""Public and transport boundaries for recurring/activation tools."""

from pathlib import Path

import pytest
from mcp.server.fastmcp.exceptions import ToolError
from test_writes import PROGRAMME, Synthetic

from mythtv_mcp.client import Backend
from mythtv_mcp.server import create_server
from mythtv_mcp.validation import BackendError


@pytest.mark.parametrize(
    "endpoint",
    [
        "DeleteRecording",
        "RemoveRecorded",
        "RemoveRecordSchedule",
        "DeleteRecordSchedule",
        "StopRecording",
        "DeleteOldRecorded",
        "UpdateRecordSchedule",
    ],
)
@pytest.mark.parametrize("method", ["GET", "POST", "DELETE"])
async def test_no_deletion_or_general_update_endpoint(endpoint, method):
    with pytest.raises(ValueError, match="Endpoint"):
        await Backend("http://synthetic.invalid", enable_writes=True).request(
            "/Dvr/" + endpoint, {}, method=method
        )


@pytest.mark.parametrize(
    "name,arguments",
    [
        (
            "prepare_recording",
            {"channel_id": 1001, "start_time": PROGRAMME["StartTime"], "mode": "daily"},
        ),
        (
            "prepare_recording",
            {
                "channel_id": 1001,
                "start_time": PROGRAMME["StartTime"],
                "new_episodes_only": "true",
            },
        ),
        (
            "prepare_recording",
            {
                "channel_id": 1001,
                "start_time": PROGRAMME["StartTime"],
                "end_padding": True,
            },
        ),
        (
            "prepare_recording_rule_activation",
            {"record_rule_id": 77, "active": "false"},
        ),
        (
            "prepare_recording_rule_activation",
            {"record_rule_id": 77, "active": False, "delete": True},
        ),
    ],
)
async def test_strict_public_choices(name, arguments):
    fixture = Synthetic()
    with pytest.raises((ValueError, ToolError)):
        await create_server(fixture.client()).call_tool(name, arguments)
    assert not fixture.posts


async def test_recurring_stale_programme_and_existing_rule():
    fixture = Synthetic()
    api = fixture.client()
    p = await api.prepare_recording(1001, PROGRAMME["StartTime"], mode="series")
    fixture.programme["SeriesId"] = "Changed"
    with pytest.raises(BackendError, match="stale"):
        await api.apply_recording(p["confirmation_token"])
    fixture.created = {"Id": "99"}
    with pytest.raises(BackendError, match="already"):
        await api.prepare_recording(1001, PROGRAMME["StartTime"], mode="all")
    assert not fixture.posts


async def test_recurring_expired_token(monkeypatch):
    fixture = Synthetic()
    api = fixture.client()
    p = await api.prepare_recording(1001, PROGRAMME["StartTime"], mode="channel")
    monkeypatch.setattr("mythtv_mcp.operations.time.monotonic", lambda: float("inf"))
    with pytest.raises(ValueError, match="token"):
        await api.apply_recording(p["confirmation_token"])
    assert not fixture.posts


async def test_documentation_covers_all_tools():
    root = Path(__file__).parents[1]
    for name in ("README.md", "SKILL.md"):
        document = (root / name).read_text()
        for tool in await create_server(Synthetic().client()).list_tools():
            assert f"`{tool.name}`" in document, (name, tool.name)
