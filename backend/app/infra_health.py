"""Private Compose probes. Redis availability is independent of demo API readiness."""

import sys
from http.client import HTTPConnection

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text

from .db import make_engine
from .redis_connection import RedisSettings
from .services.listing_cache import ListingCache
from .services.egress import EgressCoordinator, Policy


def check_backend():
    http = HTTPConnection("127.0.0.1", 8000, timeout=2)
    try:
        http.request("GET", "/openapi.json")
        with http.getresponse() as response:
            if response.status != 200:
                return False
    finally:
        http.close()
    expected = ScriptDirectory.from_config(Config("alembic.ini")).get_current_head()
    engine = make_engine()
    try:
        with engine.connect() as conn:
            return conn.scalar(text("SELECT version_num FROM alembic_version")) == expected
    finally:
        engine.dispose()


def check_redis():
    settings = RedisSettings.from_env()
    if settings is None:
        return False
    with settings.connect() as client:
        return ListingCache(client, settings).ready()


def check_egress():
    settings, policy = RedisSettings.from_env(), Policy.from_env()
    if settings is None or policy is None:
        return False
    with settings.connect() as client:
        return EgressCoordinator(ListingCache(client, settings), policy).ready()


def main():
    checks = {"backend": check_backend, "redis": check_redis, "egress": check_egress}
    if len(sys.argv) != 2 or sys.argv[1] not in checks:
        print("Usage: python -m app.infra_health {backend|redis|egress}", file=sys.stderr)
        return 2
    target = sys.argv[1]
    try:
        if checks[target]():
            print(f"{target}: ready")
            return 0
    except Exception:
        # Connection errors may include credentials or internal endpoints.
        pass
    print(f"{target}: unavailable", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
