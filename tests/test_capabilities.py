"""Synthetic WSDL fixtures, never imported from a live backend."""

import httpx
import pytest

from mythtv_mcp.client import Backend, BackendError

WSDL = b"""<definitions xmlns="http://schemas.xmlsoap.org/wsdl/"><portType name="Dvr"><operation name="GetRecordedList"/><operation name="DeleteRecording"/></portType><binding><operation name="GetRecordedList"/></binding></definitions>"""


async def test_capabilities():
    paths = []

    def handle(request):
        paths.append(request.url.path)
        return httpx.Response(200, content=WSDL)

    result = await Backend(
        "http://backend.invalid", transport=httpx.MockTransport(handle)
    ).capabilities()
    assert paths == ["/Dvr/wsdl", "/Guide/wsdl", "/Myth/wsdl"]
    assert result["services"]["Dvr"]["operations"] == [
        "DeleteRecording",
        "GetRecordedList",
    ]
    assert result["services"]["Dvr"]["enabled_read_methods"] == ["GetRecordedList"]


@pytest.mark.parametrize(
    "xml",
    [
        b"<bad",
        b"<html/>",
        b'<!DOCTYPE x [<!ENTITY a "SECRET">]><definitions xmlns="http://schemas.xmlsoap.org/wsdl/">&a;</definitions>',
    ],
)
async def test_bad_wsdl(xml):
    api = Backend(
        "http://backend.invalid",
        transport=httpx.MockTransport(lambda r: httpx.Response(200, content=xml)),
    )
    with pytest.raises(BackendError, match="Invalid backend response"):
        await api.capabilities()
