"""All backend payloads in this suite are synthetic, not live captures."""

import httpx
import pytest

from mythtv_mcp import client

PROGRAM = {
    "Title": "Synthetic News",
    "SubTitle": "Evening",
    "StartTime": "2026-01-01T20:00:00Z",
    "EndTime": "2026-01-01T21:00:00Z",
    "Channel": {"ChanId": "1001", "ChannelName": "Synthetic TV"},
    "Recording": {"RecordedId": "42", "RecordId": "7", "Status": "-3"},
}


@pytest.mark.parametrize(
    ("kind", "method", "extra"),
    [
        ("upcoming", "GetUpcomingList", {"ShowAll": "false"}),
        ("conflicts", "GetConflictList", {}),
        ("expiring", "GetExpiringList", {}),
    ],
)
async def test_other_program_lists(kind, method, extra):
    def handle(request):
        assert request.url.path == "/Dvr/" + method
        assert dict(request.url.params) == {"StartIndex": "4", "Count": "2", **extra}
        return httpx.Response(
            200,
            json={
                "ProgramList": {
                    "Programs": [],
                    "TotalAvailable": "4",
                    "StartIndex": "4",
                    "Count": "0",
                }
            },
        )

    api = client.Backend(
        "http://backend.invalid", transport=httpx.MockTransport(handle)
    )
    assert (await api.list_programs(kind, 4, 2))["next_start_index"] is None


async def test_single_recording():
    def handle(request):
        assert request.url.path == "/Dvr/GetRecorded"
        assert dict(request.url.params) == {"RecordedId": "42"}
        return httpx.Response(200, json={"Program": PROGRAM})

    api = client.Backend(
        "http://backend.invalid", transport=httpx.MockTransport(handle)
    )
    assert (await api.get_recording(42))["record_rule_id"] == 7


async def test_rules():
    def handle(request):
        assert request.url.path == "/Dvr/GetRecordScheduleList"
        return httpx.Response(
            200,
            json={
                "RecRuleList": {
                    "RecRules": [
                        {
                            "Id": "7",
                            "Title": "Synthetic rule",
                            "Type": "All Record",
                            "Inactive": "false",
                        }
                    ],
                    "TotalAvailable": "1",
                    "StartIndex": "0",
                    "Count": "1",
                }
            },
        )

    api = client.Backend(
        "http://backend.invalid", transport=httpx.MockTransport(handle)
    )
    result = await api.list_rules()
    assert result["items"] == [
        {
            "record_rule_id": 7,
            "title": "Synthetic rule",
            "type": "All Record",
            "inactive": False,
        }
    ]


async def test_tuners():
    def handle(request):
        assert request.url.path == "/Dvr/GetEncoderList"
        return httpx.Response(
            200,
            json={
                "EncoderList": {
                    "Encoders": [
                        {
                            "Id": "2",
                            "State": "7",
                            "Connected": "true",
                            "Recording": PROGRAM,
                        }
                    ]
                }
            },
        )

    api = client.Backend(
        "http://backend.invalid", transport=httpx.MockTransport(handle)
    )
    result = await api.tuners()
    assert result["items"][0]["state"] == "7"
    assert result["items"][0]["recording"]["recorded_id"] == 42
    assert result["items"][0]["connected"] is True


def test_program_channel_and_recording_times():
    result = client.program(
        {
            **PROGRAM,
            "Recording": {
                **PROGRAM["Recording"],
                "StartTs": "2026-01-01T19:59:00Z",
                "EndTs": "2026-01-01T21:01:00Z",
            },
        }
    )
    assert result["channel_id"] == 1001
    assert result["channel_name"] == "Synthetic TV"
    assert result["recording_start_time"] == "2026-01-01T19:59:00Z"
    assert result["recording_end_time"] == "2026-01-01T21:01:00Z"


async def test_recordings_round_trip():
    def handle(request):
        assert request.method == "GET"
        assert request.url.path == "/Dvr/GetRecordedList"
        assert dict(request.url.params) == {
            "StartIndex": "0",
            "Count": "20",
            "Descending": "true",
        }
        assert request.headers["Authorization"] == "synthetic-token"
        assert request.headers["Accept"] == "application/json"
        return httpx.Response(
            200,
            json={
                "ProgramList": {
                    "Programs": [PROGRAM],
                    "TotalAvailable": "3",
                    "StartIndex": "0",
                    "Count": "1",
                }
            },
        )

    api = client.Backend(
        "http://backend.invalid:6544",
        "synthetic-token",
        transport=httpx.MockTransport(handle),
    )
    result = await api.list_programs("recordings")
    assert result["items"][0]["recorded_id"] == 42
    assert result["items"][0]["record_rule_id"] == 7
    assert result["items"][0]["status"] == "-3"
    assert result["items"][0]["start_time"] == "2026-01-01T20:00:00Z"
    assert result["total_available"] == 3
    assert result["next_start_index"] == 1
