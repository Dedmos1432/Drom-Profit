"""Isolated transport worker with per-hop authorization over private pipes."""

import base64
import json
import os
import queue
import subprocess
import sys
import threading
import time
from dataclasses import asdict
from pathlib import Path

from .encoding import declared_charset
from .errors import ListingImportError
from .safe_http import HttpLimits, HttpResponse, PermitExpired, SafeHttpClient
from .urls import HostAllowlist, validate_live_url

_BACKEND_ROOT = Path(__file__).resolve().parents[3]
_WORKER_CODE = (
    "import sys; sys.path.insert(0, sys.argv[1]); "
    "from app.services.listings.http_worker import main; main()"
)
_HEADER_LIMIT = 8192


def _write(pipe, value):
    pipe.write(json.dumps(value, allow_nan=False, separators=(",", ":")).encode() + b"\n")
    pipe.flush()


def _read_frames(pipe, frames, limit):
    try:
        for line in iter(lambda: pipe.readline(limit), b""):
            if not line.endswith(b"\n"):
                break
            frames.put(line)
    except OSError:
        pass
    finally:
        frames.put(None)


def get_html(*args) -> HttpResponse:
    """The historical preview path has no egress authority."""
    raise ListingImportError("source_unavailable", "Для HTTP требуется разрешение egress")


def guarded_get_html(target, hosts, redirects, limits, coordinator, flight) -> HttpResponse:
    deadline = min(flight.budget.deadline, time.monotonic() + limits.total_timeout)
    if time.monotonic() >= deadline:
        raise ListingImportError("source_unavailable", reason="source_timeout")
    request = {
        "url": target.canonical, "hosts": hosts.entries, "redirects": redirects,
        "limits": asdict(limits), "deadline": deadline,
    }
    environment = {key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR") if key in os.environ}
    try:
        with subprocess.Popen(
            [sys.executable, "-I", "-S", "-B", "-c", _WORKER_CODE, str(_BACKEND_ROOT)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            env=environment,
        ) as process:
            try:
                _write(process.stdin, request)
                frames = queue.Queue()
                reader = threading.Thread(target=_read_frames, daemon=True, args=(
                    process.stdout, frames, limits.max_bytes * 2 + _HEADER_LIMIT,
                ))
                reader.start()
                return _exchange(process.stdin, frames, request, coordinator, flight)
            finally:
                # The worker may be blocked in DNS, TLS or HTTP. Only acknowledged
                # outcomes can clear Redis pending state. Reap even on cancellation.
                if process.poll() is None:
                    process.kill()
                process.wait()
    except queue.Empty:
        raise ListingImportError("source_unavailable", reason="source_timeout") from None
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        raise ListingImportError("source_unavailable", "Сбой сетевого процесса") from None


def _exchange(pipe, frames, request, coordinator, flight):
    deadline = request["deadline"]
    active = None
    sent = 0
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise queue.Empty
        line = frames.get(timeout=remaining)
        if line is None:
            raise ValueError("Worker exited without a result")
        frame = json.loads(line)
        match frame["event"]:
            case "send":
                if active is not None or sent > request["limits"]["max_redirects"]:
                    raise ValueError("Unexpected permit request")
                # Admission shares the command's wait budget and also fits this worker's hard deadline.
                operation_deadline = flight.budget.deadline
                flight.budget.deadline = deadline
                try:
                    active = coordinator.reserve(flight)
                    try:
                        coordinator.start(active)
                        if time.monotonic() >= min(active.latest_start, deadline):
                            raise PermitExpired()
                    except Exception:
                        # The worker is blocked in a read, with no grants sent for this hop.
                        coordinator.abort_before_send(active)
                        raise
                finally:
                    flight.budget.deadline = operation_deadline
                _write(pipe, {"latest_start": min(active.latest_start, deadline)})
                sent += 1
            case "closed":
                if active is None:
                    raise ValueError("No matching permit")
                if frame["status"] == 429:
                    raise coordinator.rate_limited(active, frame["retry_after_seconds"])
                coordinator.complete(active)
                active = None
            case "unsent":
                if active is None:
                    raise ValueError("No matching permit")
                coordinator.abort_before_send(active)
                active = None
            case "error":
                raise ListingImportError(frame["code"], retry_after_seconds=frame.get("retry_after_seconds"),
                                         reason=frame.get("reason"))
            case "result":
                if active is not None or not sent:
                    raise ValueError("No acknowledged HTTP response")
                hosts = HostAllowlist((*request["hosts"], *request["redirects"]))
                url = validate_live_url(frame["url"], hosts)
                body = base64.b64decode(frame["body"], validate=True)
                if len(body) > request["limits"]["max_bytes"]:
                    raise ValueError("Worker exceeded body limit")
                return HttpResponse(url, 200, frame["headers"], body)
            case _:
                raise ValueError("Unknown worker event")


def main():
    request = json.loads(sys.stdin.buffer.readline(_HEADER_LIMIT))
    deadline = request["deadline"]

    def grant():
        _write(sys.stdout.buffer, {"event": "send"})
        return min(json.loads(sys.stdin.buffer.readline(_HEADER_LIMIT))["latest_start"], deadline)

    def closed(status, retry):
        _write(sys.stdout.buffer, {"event": "closed", "status": status, "retry_after_seconds": retry})

    try:
        client = SafeHttpClient(
            HostAllowlist(request["hosts"]), HttpLimits(**request["limits"]),
            redirect_hosts=tuple(request["redirects"]), before_send=grant, hop_closed=closed, strict=True,
        )
        response = client.get_html(request["url"], deadline=deadline)
        charset = declared_charset(response.headers.get("content-type", ""))
        headers = {"content-type": f"text/html; charset={charset}"} if charset and len(charset) <= 32 else {}
        result = {
            "event": "result", "url": response.url.canonical, "headers": headers,
            "body": base64.b64encode(response.body).decode("ascii"),
        }
    except ListingImportError as error:
        if isinstance(error, PermitExpired):
            _write(sys.stdout.buffer, {"event": "unsent"})
        result = {"event": "error", "code": error.code, "retry_after_seconds": error.retry_after_seconds,
                  "reason": error.reason}
    _write(sys.stdout.buffer, result)
