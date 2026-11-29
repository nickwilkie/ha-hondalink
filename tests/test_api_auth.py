"""A session Honda no longer accepts comes back as HTTP 401, which _send raises as
HondaLinkAuthError. _request_api should sign in again once and resend, the same as
for a 401 in the reply body, instead of failing on the dead token every time."""
from __future__ import annotations

import asyncio
import importlib
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _load_api_module():
    if "hondalink_under_test" not in sys.modules:
        pkg = types.ModuleType("hondalink_under_test")
        pkg.__path__ = [str(ROOT)]
        sys.modules["hondalink_under_test"] = pkg
    return importlib.import_module("hondalink_under_test.api")


api_module = _load_api_module()
HondaLinkAPI = api_module.HondaLinkAPI
HondaLinkAuthError = api_module.HondaLinkAuthError

OK = {"Header": {"ErrorCode": ""}, "Body": {"ok": True}}
BODY_401 = {"Header": {"ErrorCode": "401"}, "Body": {}}


class _StubAPI(HondaLinkAPI):
    """_send replays the given outcomes (a dict is a reply, an exception is raised);
    async_login just hands out a new token."""

    def __init__(self, outcomes):
        self.session = None
        self.access_token = "old-token"
        self.expires_at = float("inf")
        self.hidas_ident = "ident"
        self._outcomes = list(outcomes)
        self.sent_tokens = []
        self.logins = 0

    async def async_login(self):
        self.logins += 1
        self.access_token = f"new-token-{self.logins}"

    def _api_headers(self):
        return {"Authorization": f"Bearer {self.access_token}"}

    async def _send(self, method, url, *, headers, data=None, json_body=None):
        self.sent_tokens.append(headers["Authorization"])
        outcome = self._outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def _run(coro):
    return asyncio.run(coro)


def test_http_401_signs_in_again_and_resends():
    api = _StubAPI([HondaLinkAuthError("HondaLink authorization failed"), OK])
    assert _run(api._request_api("GET", "/REST/NGT/MyVehicle/1.0")) == OK
    assert api.logins == 1
    assert api.sent_tokens == ["Bearer old-token", "Bearer new-token-1"]


def test_body_401_still_signs_in_again():
    api = _StubAPI([BODY_401, OK])
    assert _run(api._request_api("GET", "/REST/NGT/MyVehicle/1.0")) == OK
    assert api.logins == 1


def test_http_401_after_a_fresh_sign_in_raises():
    api = _StubAPI([HondaLinkAuthError("first"), HondaLinkAuthError("second")])
    with pytest.raises(HondaLinkAuthError, match="second"):
        _run(api._request_api("GET", "/REST/NGT/MyVehicle/1.0"))
    assert api.logins == 1


def test_no_retry_raises_without_signing_in():
    api = _StubAPI([HondaLinkAuthError("HondaLink authorization failed")])
    with pytest.raises(HondaLinkAuthError):
        _run(api._request_api("GET", "/REST/NGT/MyVehicle/1.0", retry=False))
    assert api.logins == 0
