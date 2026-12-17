"""Synthetic malicious and invalid HTTP responses; no real backend access."""

import httpx
import pytest

from mythtv_mcp import client


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "http://user:pass@backend.invalid",
        "http://backend.invalid/path",
        "http://backend.invalid?secret=x",
        "http://backend.invalid/#x",
        "not a url",
    ],
)
def test_invalid_destination(url):
    with pytest.raises(ValueError, match="Invalid backend configuration"):
        client.Backend(url)


@pytest.mark.parametrize(
    ("start", "count"),
    [(-1, 20), (0, 0), (0, 101), (True, 20), (0, "2"), (1_000_001, 1)],
)
async def test_pagination_bounds(start, count):
    api = client.Backend(
        "http://backend.invalid",
        transport=httpx.MockTransport(lambda r: pytest.fail("must not request")),
    )
    with pytest.raises(ValueError, match="Invalid pagination"):
        await api.list_programs("recordings", start, count)


@pytest.mark.parametrize("status", [301, 401, 404, 500])
async def test_http_errors_sanitized(status):
    api = client.Backend(
        "http://backend.invalid",
        transport=httpx.MockTransport(
            lambda r: httpx.Response(
                status, text="SECRET", headers={"location": "http://evil.invalid"}
            )
        ),
    )
    with pytest.raises(client.BackendError) as error:
        await api.list_programs("recordings")
    assert "SECRET" not in str(error.value)
    assert "backend.invalid" not in str(error.value)


async def test_allowlist():
    api = client.Backend(
        "http://backend.invalid",
        transport=httpx.MockTransport(lambda r: pytest.fail("must not request")),
    )
    with pytest.raises(ValueError, match="Endpoint not allowed"):
        await api.request("/Myth/GetConnectionInfo", {})


async def test_timeout_sanitized():
    def handle(request):
        raise httpx.ReadTimeout("SECRET URL")

    api = client.Backend(
        "http://backend.invalid", transport=httpx.MockTransport(handle)
    )
    with pytest.raises(client.BackendError, match="Backend request failed"):
        await api.list_programs("recordings")


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"ProgramList": []},
        {"ProgramList": {"Programs": "bad", "TotalAvailable": 1}},
        {"ProgramList": {"Programs": [{}], "TotalAvailable": 1}},
        {"ProgramList": {"Programs": [], "TotalAvailable": True}},
        {"ProgramList": {"Programs": [], "TotalAvailable": -1}},
        {"ProgramList": {"Programs": [], "TotalAvailable": 2, "Count": 1}},
    ],
)
async def test_invalid_shapes(payload):
    api = client.Backend(
        "http://backend.invalid",
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json=payload)),
    )
    with pytest.raises(client.BackendError, match="Invalid backend response"):
        await api.list_programs("recordings")


@pytest.mark.parametrize("recorded_id", [0, -1, True, "42", 2**31])
async def test_recorded_id_bounds(recorded_id):
    api = client.Backend(
        "http://backend.invalid",
        transport=httpx.MockTransport(lambda r: pytest.fail("must not request")),
    )
    with pytest.raises(ValueError, match="Invalid recorded_id"):
        await api.get_recording(recorded_id)


@pytest.mark.parametrize(
    "item",
    [
        {"Title": 5},
        {"Title": "x", "Recording": []},
        {"Title": "x", "StartTime": "yesterday"},
        {"Title": "x", "Recording": {"RecordedId": True}},
        {"Title": "x", "Recording": {"Status": {"password": "SECRET"}}},
    ],
)
def test_invalid_program(item):
    with pytest.raises(client.BackendError, match="Invalid backend response"):
        client.program(item)


def test_utc_normalization():
    assert (
        client.program(
            {"Title": "synthetic", "StartTime": "2026-01-01T21:00:00+01:00"}
        )["start_time"]
        == "2026-01-01T20:00:00Z"
    )


async def test_response_limit():
    api = client.Backend(
        "http://backend.invalid",
        transport=httpx.MockTransport(
            lambda r: httpx.Response(
                200, content=b" " * (client.MAX_RESPONSE_BYTES + 1)
            )
        ),
    )
    with pytest.raises(client.BackendError, match="response too large"):
        await api.list_programs("recordings")
