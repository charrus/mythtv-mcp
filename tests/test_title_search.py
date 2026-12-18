"""Title discovery uses synthetic guide responses only."""

from datetime import UTC, datetime, timedelta

import httpx
import pytest

from mythtv_mcp.client import Backend
from mythtv_mcp.validation import BackendError, guide_candidate


async def test_title_search_filters_one_backend_page_and_keeps_cursor():
    calls = []
    now = datetime.now(UTC).replace(microsecond=0)
    start = (now + timedelta(hours=1)).isoformat()
    end = (now + timedelta(hours=2)).isoformat()

    def handle(request):
        calls.append(dict(request.url.params))
        return httpx.Response(
            200,
            json={
                "ProgramList": {
                    "StartIndex": 0,
                    "Count": 2,
                    "TotalAvailable": 3,
                    "Programs": [
                        {
                            "Title": title,
                            "StartTime": start,
                            "EndTime": end,
                            "Channel": {"ChanId": 1001},
                            "ProgramId": "P1",
                            "SeriesId": "S1",
                            "VideoProps": "2",
                        }
                        for title in ["Example Extra", "Example"]
                    ],
                }
            },
        )

    api = Backend("http://synthetic.invalid", transport=httpx.MockTransport(handle))
    result = await api.search_guide_programmes("Example", count=2)
    assert [p["title"] for p in result["items"]] == ["Example"]
    assert result["items"][0]["hd"] is True
    assert result["items"][0]["program_id"] == "P1"
    assert result["items"][0]["series_id"] == "S1"
    assert result["next_start_index"] == 2
    assert result["scanned_count"] == 2
    assert result["backend_total_available"] == 3
    assert result["count"] == 1
    assert calls[0]["TitleFilter"] == "Example"
    assert calls[0]["ChanId"] == "0"
    assert calls[0]["GroupBy"] == "None"
    assert datetime.fromisoformat(calls[0]["StartTime"]) >= now
    assert datetime.fromisoformat(calls[0]["EndTime"]) - datetime.fromisoformat(
        calls[0]["StartTime"]
    ) == timedelta(days=14)


def candidate(**changes):
    now = datetime.now(UTC).replace(microsecond=0)
    return {
        "Title": "Example",
        "StartTime": (now + timedelta(hours=1)).isoformat(),
        "EndTime": (now + timedelta(hours=2)).isoformat(),
        "Channel": {"ChanId": 1001, "ChannelName": "HD name is not evidence"},
        **changes,
    }


@pytest.mark.parametrize(
    "props,expected",
    [(None, None), (0, None), (1, False), (2, True), (3, True), ("2", True)],
)
def test_hd_metadata_not_channel_name(props, expected):
    assert guide_candidate(candidate(VideoProps=props))["hd"] is expected
    assert guide_candidate(candidate())["hd"] is None


@pytest.mark.parametrize("props", [-1, True, "HD", 65536])
def test_invalid_video_props(props):
    with pytest.raises(BackendError):
        guide_candidate(candidate(VideoProps=props))


@pytest.mark.parametrize(
    "options",
    [
        {"title": ""},
        {"title": " "},
        {"title": "x" * 257},
        {"title": "x\n"},
        {"match": "wildcard"},
        {"hd_only": "true"},
        {"horizon_days": 0},
        {"horizon_days": 15},
        {"horizon_days": True},
        {"count": 101},
        {"start_index": -1},
        {"window_start": "2099-01-01T00:00:00Z"},
        {"window_start": "2020-01-01T00:00:00"},
    ],
)
async def test_invalid_search_never_requests(options):
    def handle(request):
        pytest.fail("invalid search sent HTTP request")

    api = Backend("http://synthetic.invalid", transport=httpx.MockTransport(handle))
    with pytest.raises(ValueError):
        await api.search_guide_programmes(**{"title": "Example", **options})


async def test_literal_wildcards_partial_ambiguity_and_empty_filtered_page():
    title = r"50%_\test"
    calls = []

    def handle(request):
        params = dict(request.url.params)
        calls.append(params)
        offset = int(params["StartIndex"])
        rows = [
            candidate(Title=title + " extra", VideoProps=2),
            candidate(Title=title, VideoProps=2),
            candidate(Title=title, VideoProps=0),
        ]
        return httpx.Response(
            200,
            json={
                "ProgramList": {
                    "Programs": rows[offset : offset + 1],
                    "TotalAvailable": 3,
                    "StartIndex": offset,
                    "Count": len(rows[offset : offset + 1]),
                }
            },
        )

    api = Backend("http://synthetic.invalid", transport=httpx.MockTransport(handle))
    first = await api.search_guide_programmes(title, count=1, hd_only=True)
    assert first["items"] == []
    assert first["next_start_index"] == 1
    assert calls[0]["TitleFilter"] == r"50\%\_\\test"
    second = await api.search_guide_programmes(
        title,
        count=1,
        hd_only=True,
        start_index=first["next_start_index"],
        window_start=first["window_start"],
    )
    assert second["count"] == 1
    assert calls[0]["StartTime"] == calls[1]["StartTime"]
    third = await api.search_guide_programmes(
        title, count=1, hd_only=True, start_index=2, window_start=first["window_start"]
    )
    assert third["items"] == [] and third["next_start_index"] is None
    partial = await api.search_guide_programmes(title, match="partial", count=1)
    assert partial["items"][0]["title"] == title + " extra"
    empty = await api.search_guide_programmes(title, start_index=3)
    assert empty["next_start_index"] is None


async def test_time_bounds_utc_and_ambiguous_candidates_retained():
    now = datetime.now(UTC).replace(microsecond=0)
    rows = [
        candidate(),
        candidate(Channel={"ChanId": 1002}),
        candidate(StartTime=(now - timedelta(minutes=1)).isoformat()),
        candidate(
            StartTime=(now + timedelta(days=15)).isoformat(),
            EndTime=(now + timedelta(days=16)).isoformat(),
        ),
    ]

    def handle(request):
        return httpx.Response(
            200, json={"ProgramList": {"Programs": rows, "TotalAvailable": 4}}
        )

    result = await Backend(
        "http://synthetic.invalid", transport=httpx.MockTransport(handle)
    ).search_guide_programmes("example")
    assert [p["channel_id"] for p in result["items"]] == [1001, 1002]
    assert all(p["start_time"].endswith("Z") for p in result["items"])
