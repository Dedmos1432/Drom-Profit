"""Exercise the actual worker entry point with synthetic DNS and transport."""

import base64
import time
from types import SimpleNamespace

import pytest

from app.errors import APIError
from app.services.listings import http_worker
from app.services.listings.errors import ListingImportError
from app.services.listings.safe_http import HttpLimits
from app.services.listings.urls import HostAllowlist, validate_live_url

URL = "https://auto.drom.ru/example/hybrid/990100001.html"
HOSTS = HostAllowlist(("auto.drom.ru",))
TARGET = validate_live_url(URL, HOSTS)
BOOT = http_worker._WORKER_CODE.removesuffix("main()")


class Gate:
    def __init__(self):
        self.events = []
        self.remaining = 120

    def reserve(self, flight):
        self.events.append("reserve")
        return SimpleNamespace(latest_start=time.monotonic() + 0.25)

    def start(self, permit):
        self.events.append("start")

    def complete(self, permit):
        self.events.append("complete")

    def abort_before_send(self, permit):
        self.events.append("abort")

    def rate_limited(self, permit, seconds):
        self.events.append(("limited", seconds))
        return APIError(429, "source_rate_limited", "limited", headers={"Retry-After": str(self.remaining)})


def worker(monkeypatch, replies, body=b"ok"):
    replacement = """
from app.services.listings import safe_http
from base64 import b64decode
import os, socket, time
socket.getaddrinfo = lambda *a, **k: [(0, 0, 0, '', ('93.184.216.34', 443))]
responses = iter(REPLIES)
def transport(*args, before_send):
    assert time.monotonic() < before_send()
    status, headers = next(responses)
    if status < 0:
        os._exit(7)
    return safe_http.RawResponse(status, headers, iter((b64decode(BODY),)))
safe_http.socket_transport = transport
"""
    replacement = replacement.replace("REPLIES", repr(replies)).replace("BODY", repr(base64.b64encode(body)))
    monkeypatch.setattr(http_worker, "_WORKER_CODE", BOOT + f"exec({replacement!r}); main()")


def run(gate, seconds=4, redirects=()):
    return http_worker.guarded_get_html(
        TARGET, HOSTS, redirects, HttpLimits(total_timeout=seconds), gate,
        SimpleNamespace(budget=SimpleNamespace(deadline=time.monotonic() + seconds)),
    )


def test_worker_terminates_while_dns_is_blocked(monkeypatch):
    monkeypatch.setattr(http_worker, "_WORKER_CODE", BOOT + (
        "import socket, time; socket.getaddrinfo = lambda *a, **k: time.sleep(10); main()"
    ))
    start = time.monotonic()
    gate = Gate()
    with pytest.raises(ListingImportError) as error:
        run(gate, seconds=0.7)
    assert error.value.code == "source_unavailable"
    assert time.monotonic() - start < 3
    assert gate.events == []


def test_worker_maps_dns_failure_from_its_real_entry_point(monkeypatch):
    process_code = "import socket\ndef dns_failure(*args, **kwargs):\n    raise OSError()\nsocket.getaddrinfo = dns_failure"
    monkeypatch.setattr(http_worker, "_WORKER_CODE", BOOT + f"exec({process_code!r}); main()")
    gate = Gate()
    with pytest.raises(ListingImportError) as error:
        run(gate)
    assert error.value.code == "source_unavailable"
    assert gate.events == []


def test_redirect_requires_second_grant_and_ipc_preserves_body(monkeypatch):
    final = URL.replace("/example/", "/example-city/example/")
    worker(monkeypatch, [
        (302, {"location": final}),
        (200, {"content-type": "text/html; charset=windows-1251", "set-cookie": "synthetic-cookie"}),
    ], b"\xc0\n\xff")
    gate = Gate()
    result = run(gate)
    assert gate.events == ["reserve", "start", "complete"] * 2
    assert result.url.canonical == final
    assert result.charset == "windows-1251"
    assert result.body == b"\xc0\n\xff"
    assert "set-cookie" not in result.headers


def test_redirect_to_another_id_never_requests_a_second_permit(monkeypatch):
    worker(monkeypatch, [(302, {"location": URL.replace("990100001", "990100002")})])
    gate = Gate()
    with pytest.raises(ListingImportError) as error:
        run(gate)
    assert error.value.code == "source_identity_mismatch"
    assert gate.events == ["reserve", "start", "complete"]


@pytest.mark.parametrize(("header", "seconds"), [("120", 120), (None, None), ("bad", None)])
def test_retry_after_crosses_worker_and_is_persisted_before_429(monkeypatch, header, seconds):
    worker(monkeypatch, [(429, {"retry-after": header} if header else {})])
    gate = Gate()
    with pytest.raises(APIError) as error:
        run(gate)
    assert error.value.status_code == 429
    assert error.value.headers["Retry-After"] == "120"
    assert gate.events == ["reserve", "start", ("limited", seconds)]


def test_failed_cooldown_commit_becomes_unavailable(monkeypatch):
    worker(monkeypatch, [(429, {"retry-after": "120"})])
    gate = Gate()

    def redis_lost(*args):
        raise APIError(503, "source_unavailable", "redis lost")

    gate.rate_limited = redis_lost
    with pytest.raises(APIError) as error:
        run(gate)
    assert error.value.status_code == 503
    assert gate.events == ["reserve", "start"]


def test_confirmed_no_send_if_start_gate_fails(monkeypatch):
    worker(monkeypatch, [(200, {"content-type": "text/html"})])
    gate = Gate()

    def lost_lease(permit):
        raise APIError(503, "source_unavailable", "lease lost")

    gate.start = lost_lease
    with pytest.raises(APIError) as error:
        run(gate)
    assert error.value.status_code == 503
    assert gate.events == ["reserve", "abort"]


def test_unknown_outcome_after_send_leaves_pending(monkeypatch):
    worker(monkeypatch, [(-1, {})])
    gate = Gate()
    with pytest.raises(ListingImportError) as error:
        run(gate)
    assert error.value.code == "source_unavailable"
    assert gate.events == ["reserve", "start"]
