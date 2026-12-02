"""Private Compose probes. Redis availability is independent of demo API readiness."""

import sys
from http.client import HTTPConnection
from os import environ
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from redis import Redis
from sqlalchemy import text

from .db import make_engine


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
    secret_path = environ.get("DROM_REDIS_URL_FILE")
    url = Path(secret_path).read_text().strip() if secret_path else environ["DROM_REDIS_URL"]
    timeout = int(environ.get("DROM_REDIS_COMMAND_TIMEOUT_MS", "500")) / 1000
    connect_timeout = int(environ.get("DROM_REDIS_CONNECT_TIMEOUT_MS", "250")) / 1000
    if timeout <= 0 or connect_timeout <= 0:
        return False
    with Redis.from_url(url, socket_timeout=timeout, socket_connect_timeout=connect_timeout) as redis:
        return redis.ping() is True


def main():
    checks = {"backend": check_backend, "redis": check_redis}
    if len(sys.argv) != 2 or sys.argv[1] not in checks:
        print("Usage: python -m app.infra_health {backend|redis}", file=sys.stderr)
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
