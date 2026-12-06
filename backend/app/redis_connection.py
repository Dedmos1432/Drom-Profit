"""Redis connection settings shared by the cache and infrastructure probe."""

import re
from dataclasses import dataclass, field
from os import environ
from pathlib import Path
from urllib.parse import urlsplit

from redis import Redis
from redis.backoff import NoBackoff
from redis.exceptions import RedisError
from redis.retry import Retry


class CacheUnavailable(Exception):
    """Redis could not perform a required cache operation."""


def read_cache_value(client, key, end):
    # A Redis transaction reads bytes, TTL and server time without a concurrent replacement.
    with client.pipeline() as pipe:
        return pipe.getrange(key, 0, end).pttl(key).time().execute(raise_on_error=False)


def cache_connection_ready(client, namespace):
    access = read_cache_value(client, f"drom:listing:{namespace}:health", 0)
    return not any(isinstance(result, RedisError) for result in access) and client.ping() is True


def positive_env(name, default, maximum):
    try:
        value = int(environ.get(name, default))
        if 1 <= value <= maximum:
            return value
    except ValueError:
        pass
    raise ValueError(f"Invalid {name}") from None


@dataclass(frozen=True)
class RedisSettings:
    url: str = field(repr=False)
    namespace: str
    connect_ms: int
    command_ms: int
    ttl_seconds: int

    @classmethod
    def from_env(cls):
        path = environ.get("DROM_REDIS_URL_FILE")
        try:
            url = Path(path).read_text().strip() if path else environ.get("DROM_REDIS_URL")
            if not url and not path:
                return None
            parts = urlsplit(url)
            if parts.scheme not in {"redis", "rediss"} or not parts.hostname or parts.query or parts.fragment:
                raise ValueError
            # Validate the optional port before giving the URL to redis-py.
            _ = parts.port
        except (ValueError, OSError):
            raise ValueError("Invalid Redis connection configuration") from None
        namespace = environ.get("DROM_REDIS_NAMESPACE", "demo")
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,62}", namespace):
            raise ValueError("Invalid DROM_REDIS_NAMESPACE")
        return cls(url, namespace, positive_env("DROM_REDIS_CONNECT_TIMEOUT_MS", 250, 30_000),
                   positive_env("DROM_REDIS_COMMAND_TIMEOUT_MS", 500, 30_000),
                   positive_env("DROM_LISTING_CACHE_TTL_SECONDS", 1800, 2**31 - 1))

    def connect(self):
        try:
            return Redis.from_url(self.url, socket_timeout=self.command_ms / 1000,
                                  socket_connect_timeout=self.connect_ms / 1000,
                                  retry=Retry(NoBackoff(), 0))
        except ValueError:
            raise ValueError("Invalid Redis connection configuration") from None
