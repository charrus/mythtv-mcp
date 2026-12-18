"""Token and adversarial-input checks; all backend data is synthetic."""

import asyncio

import pytest
from test_writes import PROGRAMME, Synthetic

from mythtv_mcp.client import Backend
from mythtv_mcp.server import create_server
from mythtv_mcp.validation import BackendError


async def test_token_expiry_scope_process_and_mutation(monkeypatch):
    from mythtv_mcp import operations

    fixture = Synthetic()
    api = fixture.client()
    clock = [10.0]
    monkeypatch.setattr(operations.time, "monotonic", lambda: clock[0])
    p = await api.prepare_channel_edit(1001, icon="new.png")
    with pytest.raises(ValueError, match="token"):
        await fixture.client().apply_channel_edit(p["confirmation_token"])
    with pytest.raises(ValueError, match="token"):
        await api.apply_recording(p["confirmation_token"])
    p = await api.prepare_channel_edit(1001, icon="new.png")
    clock[0] += 301
    with pytest.raises(ValueError, match="token"):
        await api.apply_channel_edit(p["confirmation_token"])
    p = await api.prepare_recording(1001, PROGRAMME["StartTime"])
    p["rule"]["Type"] = "Record All"
    await api.apply_recording(p["confirmation_token"])
    assert fixture.posts[0]["Type"] == "Single Record"


async def test_concurrent_apply_only_posts_once():
    fixture = Synthetic()
    api = fixture.client()
    p = await api.prepare_channel_edit(1001, xmltvid="new")
    results = await asyncio.gather(
        *(api.apply_channel_edit(p["confirmation_token"]) for _ in range(2)),
        return_exceptions=True,
    )
    assert sum(isinstance(r, ValueError) for r in results) == 1
    assert len(fixture.posts) == 1


async def test_disabled_methods_never_contact_backend():
    api = Backend("http://synthetic.invalid")
    for method, args in (
        (api.prepare_recording, (1001, PROGRAMME["StartTime"])),
        (api.apply_recording, ("x" * 43,)),
        (api.prepare_channel_edit, (1001,)),
        (api.apply_channel_edit, ("x" * 43,)),
    ):
        with pytest.raises(ValueError, match="disabled"):
            await method(*args)


@pytest.mark.parametrize("value", [True, 0, -1, 2**31, "1001", 1.5])
async def test_bad_ids(value):
    api = Synthetic().client()
    with pytest.raises(ValueError):
        await api.prepare_recording(value, PROGRAMME["StartTime"])
    with pytest.raises(ValueError):
        await api.prepare_channel_edit(value, icon="new.png")


@pytest.mark.parametrize(
    "value",
    [
        "2099-01-01",
        "2099-01-01T20:00:00",
        "2099-01-01T20:00:00.123Z",
        "not a time",
        123,
    ],
)
async def test_bad_datetimes(value):
    with pytest.raises(ValueError):
        await Synthetic().client().prepare_recording(1001, value)


@pytest.mark.parametrize(
    "value",
    [
        "https://evil.invalid/icon",
        "../private",
        "file:///private",
        "x\nHeader: evil",
        "x" * 1025,
        123,
    ],
)
async def test_bad_icons(value):
    with pytest.raises(ValueError):
        await Synthetic().client().prepare_channel_edit(1001, icon=value)


async def test_unknown_arguments_and_unbounded_windows():
    fixture = Synthetic()
    server = create_server(fixture.client())
    with pytest.raises(ValueError):
        await server.call_tool(
            "prepare_channel_edit",
            {"channel_id": 1001, "icon": "new.png", "SourceID": 0},
        )
    with pytest.raises(ValueError):
        await fixture.client().list_guide_programmes(
            1001, "2099-01-01T00:00:00Z", "2099-02-01T00:00:00Z"
        )
    assert not fixture.posts


async def test_empty_programs_channel_contract():
    fixture = Synthetic()
    fixture.channel["Programs"] = []
    api = fixture.client()
    preview = await api.prepare_channel_edit(1001, icon="new.png")
    assert (await api.apply_channel_edit(preview["confirmation_token"]))["verified"]
    assert fixture.channel["Programs"] == []


async def test_missing_channel_fields_fail_closed():
    fixture = Synthetic()
    del fixture.channel["ExtendedVisible"]
    with pytest.raises(BackendError):
        await fixture.client().prepare_channel_edit(1001, xmltvid="x")
    assert not fixture.posts
