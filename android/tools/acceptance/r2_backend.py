"""R2-only entry point. Run the unchanged R1 backend with an in-process synthetic worker transport."""
from contextlib import asynccontextmanager
import json
import os
import re
from pathlib import Path

from app.main import create_app
from app.redis_connection import RedisSettings
from app.services.egress import EgressCoordinator, Policy
from app.services.listing_cache import ListingCache
from app.services.listings import http_worker
from app.services.listings.live_adapter import LiveImportAdapter
from app.services.listings.urls import HostAllowlist


HTML = Path("/r2/synthetic_live_hybrid.html").read_bytes()
# This replaces the outbound socket transport inside the sandboxed parser worker,
# exactly as in R1's test_import_modes.py. The gate still issues and verifies permits.
WORKER = f"""
from app.services.listings import safe_http
import socket
socket.getaddrinfo=lambda *a, **k: [(0, 0, 0, '', ('93.184.216.34', 443))]
def transport(_address, host, path, _headers, _limits, _deadline, *, before_send):
    assert host == 'auto.drom.ru'
    listing_id=path.rsplit('/',1)[-1].removesuffix('.html')
    assert listing_id in ('990100001','990100002','990100403','990100429','990100503')
    before_send()
    if listing_id == '990100403':
        return safe_http.RawResponse(403, {{}}, iter((b'',)))
    if listing_id == '990100429':
        return safe_http.RawResponse(429, {{'retry-after':'13'}}, iter((b'',)))
    if listing_id == '990100503':
        return safe_http.RawResponse(503, {{}}, iter((b'',)))
    body={HTML!r}.replace(b'990100001',listing_id.encode('ascii'))
    return safe_http.RawResponse(200, {{'content-type':'text/html; charset=utf-8'}}, iter((body,)))
safe_http.socket_transport=transport
"""
http_worker._WORKER_CODE = http_worker._WORKER_CODE.removesuffix("main()") + f"exec({WORKER!r}); main()"

app = create_app()
original_lifespan = app.router.lifespan_context


@asynccontextmanager
async def synthetic_lifespan(application):
    async with original_lifespan(application):
        settings = RedisSettings.from_env()
        client = settings.connect()
        phase = os.environ.get("DROM_R2_SYNTHETIC_PHASE", "")
        if phase and not re.fullmatch(r"[a-z0-9]{1,16}", phase):
            raise ValueError("Invalid isolated R2 synthetic phase")
        scope = "android-r2-575d4f2" + ("-" + phase if phase else "")
        gate = EgressCoordinator(ListingCache(client, settings), Policy(
            scope, "575d4f203efe96d44cbd9a0daf56ffa8f59",
        ))
        authority = {"generation": gate.policy.generation, "policy": gate.policy.signature,
                     "status": "ready", "next_start": 0, "cooldown_until": 0}
        # Seed only a new test scope. Reopening preserves any unresolved pending marker.
        client.set(gate.keys[0], json.dumps(authority), nx=True)
        application.state.parser.live = LiveImportAdapter(gate, HostAllowlist(("auto.drom.ru",)))
        try:
            yield
        finally:
            client.close()


app.router.lifespan_context = synthetic_lifespan
