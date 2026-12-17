"""Recurring and activation contracts, using only synthetic backends."""

import pytest
from test_writes import PROGRAMME, Synthetic

from mythtv_mcp.validation import BackendError


@pytest.mark.parametrize(
    "method,raw",
    [
        ("none", "None"),
        ("subtitle", "Subtitle"),
        ("description", "Description"),
        ("subtitle_and_description", "Subtitle and Description"),
        ("subtitle_then_description", "Subtitle then Description"),
    ],
)
async def test_duplicate_method_mapping_and_repeat_default(method, raw):
    fixture = Synthetic()
    api = fixture.client()
    p = await api.prepare_recording(
        1001, PROGRAMME["StartTime"], mode="all", duplicate_method=method
    )
    assert p["rule"]["DupMethod"] == raw
    assert p["rule"]["NewEpisOnly"] is False
    assert (await api.apply_recording(p["confirmation_token"]))["verified"]


async def test_reject_noncanonical_backend_duplicate_enum():
    fixture = Synthetic()
    fixture.template["DupIn"] = "New Episodes Only"
    with pytest.raises(BackendError, match="enums"):
        await fixture.client().prepare_recording(
            1001, PROGRAMME["StartTime"], mode="all", new_episodes_only=False
        )


async def test_template_repeat_policy_and_conflict():
    fixture = Synthetic()
    fixture.template["NewEpisOnly"] = "true"
    api = fixture.client()
    p = await api.prepare_recording(1001, PROGRAMME["StartTime"], mode="all")
    assert p["rule"]["NewEpisOnly"] is True
    p = await api.prepare_recording(
        1001, PROGRAMME["StartTime"], mode="all", new_episodes_only=False
    )
    assert p["rule"]["NewEpisOnly"] is False
    fixture.template["Filter"] = "1"
    with pytest.raises(ValueError, match="conflicts"):
        await api.prepare_recording(
            1001, PROGRAMME["StartTime"], mode="all", new_episodes_only=False
        )


@pytest.mark.parametrize("mode", ["daily", "weekly", "Record All", "power", 4, None])
async def test_invalid_mode(mode):
    fixture = Synthetic()
    with pytest.raises(ValueError):
        await fixture.client().prepare_recording(
            1001, PROGRAMME["StartTime"], mode=mode
        )
    assert not fixture.posts


async def test_series_requires_id_and_recurring_refuses_restrictive_template():
    fixture = Synthetic()
    fixture.programme["SeriesId"] = ""
    with pytest.raises(BackendError, match="series ID"):
        await fixture.client().prepare_recording(
            1001, PROGRAMME["StartTime"], mode="series"
        )
    fixture.template["Filter"] = "64"
    with pytest.raises(BackendError, match="filter"):
        await fixture.client().prepare_recording(
            1001, PROGRAMME["StartTime"], mode="all"
        )


async def test_duplicate_and_padding_choices_preserve_other_defaults():
    fixture = Synthetic()
    api = fixture.client()
    p = await api.prepare_recording(
        1001,
        PROGRAMME["StartTime"],
        mode="all",
        duplicate_method="subtitle_then_description",
        new_episodes_only=True,
        start_padding=0,
        end_padding=15,
    )
    assert p["rule"]["DupMethod"] == "Subtitle then Description"
    assert p["rule"]["NewEpisOnly"] is True
    assert p["rule"]["DupIn"] == "All Recordings"
    assert p["rule"]["StartOffset"] == 0
    assert p["rule"]["EndOffset"] == 15
    assert p["rule"]["AutoCommflag"] is True
    assert (await api.apply_recording(p["confirmation_token"]))["verified"]


@pytest.mark.parametrize(
    "options",
    [
        {"duplicate_method": "unknown"},
        {"new_episodes_only": "true"},
        {"start_padding": True},
        {"end_padding": -1},
        {"end_padding": 121},
        {"duplicate_method": "none", "new_episodes_only": True},
        {"mode": "single", "new_episodes_only": True},
    ],
)
async def test_invalid_policy_options(options):
    fixture = Synthetic()
    with pytest.raises(ValueError):
        await fixture.client().prepare_recording(
            1001, PROGRAMME["StartTime"], **{"mode": "all", **options}
        )
    assert not fixture.posts


@pytest.mark.parametrize(
    "mode,record_type,filters",
    [
        ("single", "Single Record", 0),
        ("all", "Record All", 0),
        ("channel", "Record All", 1024),
        ("series", "Record All", 128),
        ("series_channel", "Record All", 1152),
    ],
)
async def test_recurring_modes_roundtrip(mode, record_type, filters):
    fixture = Synthetic()
    api = fixture.client()
    preview = await api.prepare_recording(1001, PROGRAMME["StartTime"], mode=mode)
    assert preview["rule"]["Type"] == record_type
    assert preview["rule"]["Filter"] == filters
    assert preview["matching"]["mode"] == mode
    result = await api.apply_recording(preview["confirmation_token"])
    assert result["verified"]
    assert result["rule"]["Type"] == record_type
    assert result["rule"]["Filter"] == filters
