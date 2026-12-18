"""Activation changes preserve rule records and files, never delete."""

from copy import deepcopy
from urllib.parse import parse_qs

import httpx
import pytest
from test_writes import PROGRAMME, Synthetic

from mythtv_mcp.validation import BackendError


class ActivationSynthetic(Synthetic):
    def handle(self, request):
        if request.url.path in {
            "/Dvr/EnableRecordSchedule",
            "/Dvr/DisableRecordSchedule",
        }:
            assert request.method == "POST"
            payload = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
            self.posts.append(payload)
            assert payload == {"RecordId": "77"}
            if self.failure == "timeout":
                raise httpx.ReadTimeout("PRIVATE", request=request)
            if self.failure == "false":
                return httpx.Response(200, json={"bool": False})
            if self.failure == "malformed":
                return httpx.Response(200, json={"bool": "maybe"})
            self.created["Inactive"] = request.url.path.endswith(
                "DisableRecordSchedule"
            )
            if self.failure == "verify":
                self.created["RecPriority"] = "9"
            return httpx.Response(200, json={"bool": True})
        result = super().handle(request)
        if request.url.path == "/Dvr/AddRecordSchedule" and self.created:
            self.created.update(NextRecording="", LastDeleted="", AverageDelay="0")
        return result

    async def seed(self):
        api = self.client()
        p = await api.prepare_recording(1001, PROGRAMME["StartTime"], mode="all")
        await api.apply_recording(p["confirmation_token"])
        self.created.update(NextRecording="", LastDeleted="", AverageDelay="0")
        self.posts.clear()
        return api


@pytest.mark.parametrize(
    "field,value",
    [
        ("Title", 7),
        ("ChanId", "bad"),
        ("StartTime", "bad"),
        ("Inactive", "maybe"),
        ("Type", "Unknown"),
        ("SearchType", "Power Search"),
        ("Extra", []),
        ("Id", "88"),
    ],
)
async def test_activation_rejects_malformed_rule(field, value):
    fixture = ActivationSynthetic()
    api = await fixture.seed()
    fixture.created[field] = value
    with pytest.raises(BackendError):
        await api.prepare_recording_rule_activation(77, False)
    assert not fixture.posts


async def test_activation_schema_version_and_preservation_of_extra_fields():
    fixture = ActivationSynthetic()
    api = await fixture.seed()
    del fixture.created["LastDeleted"]
    with pytest.raises(BackendError, match="schema"):
        await api.prepare_recording_rule_activation(77, False)
    fixture.created["LastDeleted"] = ""
    fixture.version = "v37.0"
    with pytest.raises(BackendError, match="version"):
        await api.prepare_recording_rule_activation(77, False)
    fixture.version = "v36.0"
    fixture.created["Extra"] = "keep"
    p = await api.prepare_recording_rule_activation(77, False)
    assert (await api.apply_recording_rule_activation(p["confirmation_token"]))["rule"][
        "Extra"
    ] == "keep"


async def test_inspect_and_toggle_existing_daily_rule_with_signed_findday():
    fixture = ActivationSynthetic()
    api = await fixture.seed()
    fixture.created.update(Type="Record Daily", FindDay="-1")
    assert (await api.get_recording_rule(77))["FindDay"] == -1
    p = await api.prepare_recording_rule_activation(77, False)
    result = await api.apply_recording_rule_activation(p["confirmation_token"])
    assert result["rule"]["FindDay"] == "-1"


async def test_deactivate_reactivate_preserves_entire_rule():
    fixture = ActivationSynthetic()
    api = await fixture.seed()
    original = deepcopy(fixture.created)
    for active in (False, True):
        p = await api.prepare_recording_rule_activation(77, active)
        assert p["changes"] == {"active": {"before": not active, "after": active}}
        assert p["rule"]["Id"] == "77"
        result = await api.apply_recording_rule_activation(p["confirmation_token"])
        assert result["verified"] is True
        assert result["active"] is active
        assert fixture.created == {**original, "Inactive": not active}
        with pytest.raises(ValueError, match="token"):
            await api.apply_recording_rule_activation(p["confirmation_token"])
    assert fixture.posts == [{"RecordId": "77"}, {"RecordId": "77"}]


@pytest.mark.parametrize(
    "failure", ["timeout", "false", "malformed", "verify", "verify_read"]
)
async def test_activation_failures_do_not_retry(failure):
    fixture = ActivationSynthetic()
    api = await fixture.seed()
    p = await api.prepare_recording_rule_activation(77, False)
    fixture.failure = failure
    # verify_read must only fail after POST, not during the stale read.
    if failure == "verify_read":
        original = fixture.handle

        def handle(request):
            response = original(request)
            if request.method == "POST":
                fixture.failure = "verify_read"
            return response

        fixture.failure = None
        api.transport = httpx.MockTransport(handle)
    with pytest.raises(BackendError, match="unknown|rejected|verification"):
        await api.apply_recording_rule_activation(p["confirmation_token"])
    with pytest.raises(ValueError):
        await api.apply_recording_rule_activation(p["confirmation_token"])
    assert len(fixture.posts) == 1


async def test_activation_stale_expired_wrong_scope_and_noop(monkeypatch):
    fixture = ActivationSynthetic()
    api = await fixture.seed()
    with pytest.raises(ValueError, match="No"):
        await api.prepare_recording_rule_activation(77, True)
    with pytest.raises(ValueError):
        await api.prepare_recording_rule_activation(77, "false")
    p = await api.prepare_recording_rule_activation(77, False)
    fixture.created["StorageGroup"] = "Changed"
    with pytest.raises(BackendError, match="stale"):
        await api.apply_recording_rule_activation(p["confirmation_token"])
    p = await api.prepare_recording_rule_activation(77, False)
    with pytest.raises(ValueError, match="token"):
        await api.apply_recording(p["confirmation_token"])
    p = await api.prepare_recording_rule_activation(77, False)
    monkeypatch.setattr("mythtv_mcp.operations.time.monotonic", lambda: float("inf"))
    with pytest.raises(ValueError, match="token"):
        await api.apply_recording_rule_activation(p["confirmation_token"])
    assert not fixture.posts
