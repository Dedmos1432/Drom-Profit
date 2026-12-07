"""Compose the live Parser with the existing Core cache and egress coordinator."""

import logging
from os import environ
from urllib.parse import urlsplit

from ...errors import APIError
from .errors import SOURCE_MESSAGES, ListingImportError
from .html_parser import OG_IMAGE_ONLY_HOST
from .http_worker import guarded_get_html
from .live_parser import LiveParser, canonicalize_live
from .safe_http import HttpLimits
from .urls import HostAllowlist
from ..demo_adapter import CANONICAL_FAILURES, checked_snapshot, raise_failure
from ..egress import EgressCoordinator, Policy


logger = logging.getLogger('uvicorn.error.listing_import')

_PHOTO_CDN_HOSTS = frozenset(("s12.auto.drom.ru", "s31.auto.drom.ru", OG_IMAGE_ONLY_HOST))


class LiveImportAdapter:
    def __init__(
        self, coordinator: EgressCoordinator, hosts: HostAllowlist, *,
        redirects: tuple[str, ...] = (), limits: HttpLimits = HttpLimits(),
        description_allowed: bool = False, photo_hosts: HostAllowlist | None = None,
    ):
        if not (
            0 < limits.connect_timeout <= 5 and 0 < limits.read_timeout <= 10
            and 0 < limits.total_timeout <= 15 and 0 < limits.max_bytes <= 2_000_000
            and 0 <= limits.max_redirects <= 3
        ):
            raise ValueError("Invalid live transport limits")
        self.coordinator = coordinator
        self.hosts = hosts
        self.redirects = redirects
        self.limits = limits
        self.description_allowed = description_allowed
        self.photo_hosts = photo_hosts
        LiveParser.check_hosts(hosts, redirects, photo_hosts)

    @classmethod
    def from_env(cls, cache):
        if environ.get("DROM_LISTINGS_SOURCE") not in {"drom", "live", "showcase"} or (
            environ.get("DROM_LISTINGS_ACCESS_APPROVED") != "yes"
        ):
            raise ValueError("Explicit live approval is required")
        policy = Policy.from_env()
        if cache is None or policy is None:
            raise ValueError("A configured Redis authority is required")
        hosts = HostAllowlist(environ.get("DROM_LISTINGS_HOSTS", "").split(","))
        redirects = exact_hosts_from_env("DROM_LISTINGS_REDIRECT_HOSTS")
        photos = exact_hosts_from_env("DROM_LISTINGS_PHOTO_HOSTS")
        max_redirects = environ.get("DROM_LISTINGS_MAX_REDIRECTS", "3")
        if max_redirects not in {"0", "1", "2", "3"}:
            raise ValueError("Invalid live redirect limit")
        if photos and not _PHOTO_CDN_HOSTS.issuperset(photos.entries):
            raise ValueError("Expected approved Drom photo CDN hosts")
        return cls(
            EgressCoordinator(cache, policy), hosts,
            redirects=redirects.entries if redirects else (),
            limits=HttpLimits(max_redirects=int(max_redirects)),
            description_allowed=environ.get("DROM_LISTINGS_DESCRIPTION_ALLOWED") == "yes",
            photo_hosts=photos,
        )

    def canonicalize(self, url):
        result = canonicalize_live(url, self.hosts)
        if result.get("kind") == "failure":
            raise_failure(result, CANONICAL_FAILURES)
        return result

    def snapshot(self, target):
        if self.canonicalize(target["canonical_url"]) != target:
            raise_failure({"kind": "failure", "code": "source_identity_mismatch"}, {"source_identity_mismatch"})

        def fetch(flight):
            def transport(url):
                try:
                    return guarded_get_html(url, self.hosts, self.redirects, self.limits, self.coordinator, flight)
                except ListingImportError as error:
                    if error.reason is None:
                        raise
                    logger.info("listing_import reason=%s", error.reason)
                    raise APIError(503, "source_unavailable", SOURCE_MESSAGES[error.reason]) from None

            parser = LiveParser(self.hosts, transport, redirects=self.redirects,
                                description_allowed=self.description_allowed, photo_hosts=self.photo_hosts)
            return checked_snapshot(target, parser.fetch_normalized(target))

        snapshot = self.coordinator.snapshot(target, fetch)
        # Older cache entries may contain multiple photos or use a broader policy.
        photos = []
        if self.photo_hosts is not None:
            for image in snapshot["image_urls"]:
                parts = urlsplit(image)
                if parts.hostname in self.photo_hosts and not parts.query:
                    photos.append(image)
                    break
        result = snapshot | {"image_urls": photos, "image_url": next(iter(photos), None)}
        if not self.description_allowed:
            result.update(description_status="unavailable", description=None)
        return result


def exact_hosts_from_env(name):
    value = environ.get(name, "").strip()
    return HostAllowlist(value.split(",")) if value else None
