"""Route imports by their URL before obtaining a network worker or a Redis lease."""

from urllib.parse import urlsplit

from ..errors import APIError
from .demo_adapter import CANONICAL_FAILURES, raise_failure
from .listings.live_parser import canonicalize_live
from .listings.urls import HostAllowlist


LIVE_OFF = "Импорт реальных объявлений временно недоступен"
DEMO_ONLY = "Импорт реальных объявлений недоступен в демонстрационном режиме"
LIVE_ONLY = "Демонстрационные объявления недоступны в текущем режиме"


def import_mode(value):
    mode = {"drom": "live", "live": "live", "demo": "demo", "showcase": "showcase"}.get(value)
    if mode is None:
        raise ValueError("DROM_LISTINGS_SOURCE должен быть demo, live или showcase")
    return mode


class ImportRouter:
    def __init__(self, mode, demo, live, reserved_ids, configured_hosts=""):
        self.mode = mode
        self.demo = demo
        self.live = live
        self.reserved_ids = reserved_ids
        # The closed prefix check has no network side effects. An approved adapter
        # still validates against its own exact allowlist on every actual import.
        self.classification_hosts = HostAllowlist(("*.drom.ru",))
        if configured_hosts and live is None:
            try:
                hosts = HostAllowlist(configured_hosts.split(","))
                if all(host in self.classification_hosts for host in hosts.entries):
                    self.classification_hosts = hosts
            except ValueError:
                pass

    def canonicalize(self, url):
        try:
            path = urlsplit(url).path.lower()
        except ValueError:
            path = ""
        if path == "/demo" or path.startswith("/demo/"):
            try:
                target = self.demo.canonicalize(url)
            except APIError as error:
                if self.mode != "live" or error.code != "listing_unavailable":
                    raise
            if self.mode == "live":
                raise APIError(400, "unsupported_source", LIVE_ONLY)
            return target

        result = canonicalize_live(url, self.classification_hosts)
        if result.get("kind") == "failure":
            raise_failure(result, CANONICAL_FAILURES)
        if self.mode == "demo":
            raise APIError(400, "unsupported_source", DEMO_ONLY)
        if result["listing_id"] in self.reserved_ids:
            raise APIError(400, "unsupported_source", "Этот номер зарезервирован для демонстрационного объявления")
        if self.live is None:
            raise APIError(503, "source_unavailable", LIVE_OFF)
        return self.live.canonicalize(url)

    def snapshot(self, target):
        if target["provider_mode"] == "demo" and self.mode != "live":
            return self.demo.snapshot(target)
        if target["provider_mode"] == "live" and self.live is not None and self.mode != "demo":
            return self.live.snapshot(target)
        raise APIError(503, "source_unavailable", LIVE_OFF)
