"""Private Compose probes. Redis availability is independent of demo API readiness."""

import sys
from http.client import HTTPConnection
from os import environ


def check_backend():
    http = HTTPConnection("127.0.0.1", 8000, timeout=7)
    try:
        http.request("GET", "/healthz")
        with http.getresponse() as response:
            return response.status == 204
    finally:
        http.close()


def check_redis():
    from redis.exceptions import RedisError

    from .redis_connection import CacheUnavailable, RedisSettings, cache_connection_ready

    settings = RedisSettings.from_env()
    if settings is None:
        return False
    try:
        with settings.connect() as client:
            return cache_connection_ready(client, settings.namespace)
    except RedisError:
        raise CacheUnavailable("Listing cache unavailable") from None


def check_egress():
    if not (environ.get("DROM_LISTING_EGRESS_SCOPE") and environ.get("DROM_LISTING_EGRESS_GENERATION")):
        return False

    from .redis_connection import RedisSettings
    from .services.egress import EgressCoordinator, Policy
    from .services.listing_cache import ListingCache

    policy = Policy.from_env()
    if policy is None:
        return False
    settings = RedisSettings.from_env()
    if settings is None:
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
