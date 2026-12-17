"""Transport configuration tests; no network beyond synthetic loopback fixtures."""

import pytest

from mythtv_mcp.client import Backend
from mythtv_mcp.server import create_server, options


@pytest.mark.parametrize(
    "host", ["0.0.0.0", "192.0.2.1", "::", "backend.invalid", "localhost"]
)
def test_reject_nonliteral_loopback(host):
    with pytest.raises(ValueError, match="loopback"):
        create_server(Backend("http://backend.invalid"), host=host)


@pytest.mark.parametrize("host", ["127.0.0.1", "::1"])
def test_allow_loopback(host):
    assert (
        create_server(Backend("http://backend.invalid"), host=host).settings.host
        == host
    )


def test_transport_options():
    assert options([]).transport == "stdio"
    args = options(
        ["--transport", "streamable-http", "--host", "127.0.0.1", "--port", "8123"]
    )
    assert args.port == 8123
    assert args.transport == "streamable-http"
