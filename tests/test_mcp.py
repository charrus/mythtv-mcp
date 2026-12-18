"""Real MCP stdio transport against a synthetic loopback HTTP backend."""

import asyncio
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from test_capabilities import WSDL
from test_client import PROGRAM
from test_new_tools import READS

TOOLS = {
    "list_recordings",
    "get_recording",
    "list_upcoming_recordings",
    "list_recording_conflicts",
    "list_expiring_recordings",
    "list_recording_rules",
    "get_tuner_activity",
    "get_backend_capabilities",
}


@pytest.fixture
def backend_server():
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            requests.append(self.path)
            assert self.headers.get("Authorization") == "synthetic-token"
            path = self.path.split("?")[0]
            if path.endswith("wsdl"):
                body = WSDL
            elif path == "/Dvr/GetRecorded":
                body = json.dumps({"Program": PROGRAM}).encode()
            elif path == "/Dvr/GetRecordScheduleList":
                body = json.dumps(
                    {"RecRuleList": {"RecRules": [], "TotalAvailable": "0"}}
                ).encode()
            elif path == "/Dvr/GetEncoderList":
                body = json.dumps({"EncoderList": {"Encoders": []}}).encode()
            else:
                body = json.dumps(
                    {"ProgramList": {"Programs": [PROGRAM], "TotalAvailable": "1"}}
                ).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}", requests
    server.shutdown()
    server.server_close()
    thread.join()


async def test_streamable_http_initialize_call(backend_server):
    import socket

    import uvicorn
    from mcp.client.streamable_http import streamable_http_client

    from mythtv_mcp.client import Backend
    from mythtv_mcp.server import create_server

    url, requests = backend_server
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    app = create_server(
        Backend(url, "synthetic-token"), port=port
    ).streamable_http_app()
    runner = uvicorn.Server(uvicorn.Config(app, log_level="critical"))
    task = asyncio.create_task(runner.serve(sockets=[sock]))
    try:
        async with asyncio.timeout(15):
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
                await session.initialize()
                assert {
                    t.name for t in (await session.list_tools()).tools
                } == TOOLS | READS
                result = await session.call_tool("list_recordings", {})
                assert not result.isError
                assert result.structuredContent["items"][0]["recorded_id"] == 42
    finally:
        runner.should_exit = True
        await asyncio.wait_for(task, 5)
        sock.close()
    assert len(requests) == 1


async def test_stdio_initialize_discover_call(backend_server):
    url, requests = backend_server
    parameters = StdioServerParameters(
        command=sys.executable,
        args=["-m", "mythtv_mcp.server"],
        env={
            **os.environ,
            "MYTHTV_BACKEND_URL": url,
            "MYTHTV_API_TOKEN": "synthetic-token",
            "MYTHTV_ENABLE_WRITES": "false",
        },
    )
    async with (
        asyncio.timeout(30),
        stdio_client(parameters) as (read, write),
        ClientSession(read, write) as session,
    ):
        initialized = await session.initialize()
        assert initialized.serverInfo.name == "mythtv-mcp"
        tools = (await session.list_tools()).tools
        assert {tool.name for tool in tools} == TOOLS | READS
        assert all(tool.annotations.readOnlyHint for tool in tools)
        for name in sorted(TOOLS):
            result = await session.call_tool(
                name, {"recorded_id": 42} if name == "get_recording" else {}
            )
            assert not result.isError, result
            assert result.structuredContent
        before = len(requests)
        for arguments in (
            {"count": 0},
            {"count": True},
            {"count": "2"},
            {"count": 2, "url": "http://evil.invalid"},
        ):
            invalid = await session.call_tool("list_recordings", arguments)
            assert invalid.isError, arguments
            assert len(requests) == before
    assert len(requests) == 10
