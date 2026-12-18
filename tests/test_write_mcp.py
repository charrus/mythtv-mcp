"""Real MCP protocol and real HTTP POSTs to a synthetic loopback backend only."""

import asyncio
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from test_activation import ActivationSynthetic
from test_new_tools import WRITES
from test_writes import PROGRAMME


@pytest.fixture
def write_backend():
    fixture = ActivationSynthetic()

    class Handler(BaseHTTPRequestHandler):
        def dispatch(self):
            length = int(self.headers.get("Content-Length", "0"))
            request = httpx.Request(
                self.command,
                "http://synthetic.invalid" + self.path,
                content=self.rfile.read(length),
            )
            if request.url.path == "/Guide/GetProgramList":
                response = httpx.Response(
                    200,
                    json={
                        "ProgramList": {
                            "Programs": [fixture.programme],
                            "TotalAvailable": 1,
                        }
                    },
                )
            else:
                response = fixture.handle(request)
            body = response.content
            self.send_response(response.status_code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        do_GET = dispatch
        do_POST = dispatch

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}", fixture
    server.shutdown()
    server.server_close()
    thread.join()


async def roundtrip(session):
    await session.initialize()
    tools = {t.name: t for t in (await session.list_tools()).tools}
    assert WRITES <= tools.keys()
    assert len(tools) == 20
    for name, args in [
        ("prepare_channel_edit", {"channel_id": 1001, "xmltvid": "new.example"}),
        (
            "prepare_recording",
            {
                "channel_id": 1001,
                "start_time": PROGRAMME["StartTime"],
                "mode": "series_channel",
                "new_episodes_only": True,
            },
        ),
    ]:
        preview = await session.call_tool(name, args)
        assert not preview.isError, preview
        token = preview.structuredContent["confirmation_token"]
        bad = await session.call_tool(
            name.replace("prepare", "apply"),
            {"confirmation_token": token, "url": "http://evil.invalid"},
        )
        assert bad.isError
        applied = await session.call_tool(
            name.replace("prepare", "apply"), {"confirmation_token": token}
        )
        assert not applied.isError, applied
        assert applied.structuredContent["verified"]
        duplicate = await session.call_tool(
            name.replace("prepare", "apply"), {"confirmation_token": token}
        )
        assert duplicate.isError
    for active in (False, True):
        preview = await session.call_tool(
            "prepare_recording_rule_activation",
            {"record_rule_id": 77, "active": active},
        )
        assert not preview.isError, preview
        applied = await session.call_tool(
            "apply_recording_rule_activation",
            {"confirmation_token": preview.structuredContent["confirmation_token"]},
        )
        assert not applied.isError, applied
        assert applied.structuredContent["active"] is active
    for name, args in [
        ("get_channel", {"channel_id": 1001}),
        (
            "get_guide_programme",
            {"channel_id": 1001, "start_time": PROGRAMME["StartTime"]},
        ),
        ("get_recording_rule", {"record_rule_id": 77}),
    ]:
        result = await session.call_tool(name, args)
        assert not result.isError, result
        assert result.structuredContent


async def test_stdio_write_roundtrip(write_backend):
    url, fixture = write_backend
    parameters = StdioServerParameters(
        command=sys.executable,
        args=["-m", "mythtv_mcp.server"],
        env={
            **os.environ,
            "MYTHTV_BACKEND_URL": url,
            "MYTHTV_ENABLE_WRITES": "true",
            "MYTHTV_API_TOKEN": "synthetic-token",
        },
    )
    async with (
        asyncio.timeout(30),
        stdio_client(parameters) as (read, write),
        ClientSession(read, write) as session,
    ):
        await roundtrip(session)
    assert len(fixture.posts) == 4
    assert fixture.channel["XMLTVID"] == "new.example"
    assert fixture.created["Id"] == "77"


@pytest.mark.parametrize(
    "mode,expected",
    [("one", "Record One"), ("all", "Record All"), ("series", "Record All")],
)
async def test_stdio_title_hd_roundtrip(write_backend, mode, expected):
    from datetime import UTC, datetime, timedelta

    url, fixture = write_backend
    now = datetime.now(UTC).replace(microsecond=0)
    fixture.programme.update(
        {
            "StartTime": (now + timedelta(hours=1)).isoformat(),
            "EndTime": (now + timedelta(hours=2)).isoformat(),
            "VideoProps": "2",
        }
    )
    parameters = StdioServerParameters(
        command=sys.executable,
        args=["-m", "mythtv_mcp.server"],
        env={**os.environ, "MYTHTV_BACKEND_URL": url, "MYTHTV_ENABLE_WRITES": "true"},
    )
    async with (
        asyncio.timeout(30),
        stdio_client(parameters) as (read, write),
        ClientSession(read, write) as session,
    ):
        await session.initialize()
        found = await session.call_tool(
            "search_guide_programmes", {"title": "Synthetic Future", "hd_only": True}
        )
        assert not found.isError, found
        candidates = found.structuredContent["items"]
        assert len(candidates) == 1
        candidate = candidates[0]
        assert candidate["hd"] is True
        preview = await session.call_tool(
            "prepare_recording",
            {
                "channel_id": candidate["channel_id"],
                "start_time": candidate["start_time"],
                "mode": mode,
                "hd_only": True,
            },
        )
        assert not preview.isError, preview
        assert preview.structuredContent["rule"]["Type"] == expected
        applied = await session.call_tool(
            "apply_recording",
            {"confirmation_token": preview.structuredContent["confirmation_token"]},
        )
        assert not applied.isError, applied
        assert applied.structuredContent["verified"]
        assert applied.structuredContent["rule"]["Filter"] & 32
    assert len(fixture.posts) == 1


async def test_http_write_roundtrip(write_backend):
    import socket

    import uvicorn
    from mcp.client.streamable_http import streamable_http_client

    from mythtv_mcp.client import Backend
    from mythtv_mcp.server import create_server

    url, fixture = write_backend
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    app = create_server(
        Backend(url, enable_writes=True), port=port
    ).streamable_http_app()
    runner = uvicorn.Server(uvicorn.Config(app, log_level="critical"))
    task = asyncio.create_task(runner.serve(sockets=[sock]))
    try:
        async with asyncio.timeout(30):
            while not runner.started:
                if task.done():
                    await task
                await asyncio.sleep(0.01)
            async with (
                streamable_http_client(f"http://127.0.0.1:{port}/mcp") as (
                    read,
                    write,
                    _,
                ),
                ClientSession(read, write) as session,
            ):
                await roundtrip(session)
    finally:
        runner.should_exit = True
        await asyncio.wait_for(task, 5)
        sock.close()
    assert len(fixture.posts) == 4
