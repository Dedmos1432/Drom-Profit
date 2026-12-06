"""Offline normalization and the synchronous v1 interface for the guarded worker."""

import re
from collections.abc import Callable
from datetime import datetime, timezone
from decimal import Decimal

from pydantic import ValidationError

from ...wire import ListingSnapshot, OriginalCharacteristics
from .contract import CanonicalListing, ImportFailure, SnapshotEnvelope
from .encoding import declared_charset, decode_html
from .errors import ListingImportError
from .html_parser import extract_listing_fields
from .normalize import clean_text, parse_mileage, parse_power, parse_price
from .safe_http import HttpResponse
from .urls import HostAllowlist, ListingUrl, validate_live_url

_INTEGER = re.compile(r"[0-9]+")
_VOLUME = re.compile(
    r"([0-9]+(?:[.,][0-9]+)?)\s*(л\.?|l|см3|см³|куб\.?\s*см\.?|cc)", re.I
)
_STEERING = {"левый": "left", "правый": "right", "left": "left", "right": "right"}
_CONTACT = re.compile(
    r"(?<!\d)(?:\+?[78][\s().-]*)?(?:\d[\s().-]*){9}\d(?!\d)"
    r"|[\w.+-]+@[\w.-]+\.[a-zа-я]{2,}|(?:https?://|t\.me/|wa\.me/)[^\s<>]*|@\w{4,}", re.I,
)


def text_field(value, limit=500):
    if isinstance(value, str) and re.search(r"[\x00\ud800-\udfff]", value):
        return None
    return clean_text(value, limit)


def integer(value, minimum, maximum):
    if isinstance(value, str) and len(value) <= 16 and _INTEGER.fullmatch(value.strip()):
        value = int(value)
    return value if type(value) is int and minimum <= value <= maximum else None


def engine_volume(value):
    match = _VOLUME.fullmatch(value.strip()) if isinstance(value, str) else None
    if not match:
        return None
    amount = Decimal(match[1].replace(",", "."))
    if match[2].lower().startswith(("см", "куб", "cc")):
        amount /= 1000
    return float(amount) if 0 < amount <= 100 and amount == round(amount, 3) else None


def seller_text(raw, allowed):
    if not allowed or not isinstance(raw, str):
        return "unavailable", None
    value = raw.strip()
    if not value:
        return "absent", None
    if len(value) > 100_000:
        return "unavailable", None
    if re.search(r"[\ud800-\udfff]", value):
        value = value.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "ignore")
    value = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]", "", value).strip()
    if not value or not _CONTACT.sub("", value).strip():
        return "unavailable", None
    value = _CONTACT.sub(lambda match: "[контакт скрыт]" + "\n" * match[0].count("\n"), value)
    return ("available", value) if len(value) <= 100_000 else ("unavailable", None)


def snapshot_from_html(
    html: str,
    target: CanonicalListing,
    final_url: ListingUrl,
    *,
    description_allowed: bool = False,
    photo_hosts: HostAllowlist | None = None,
    fetched_at: datetime | None = None,
) -> SnapshotEnvelope:
    if target.provider_mode != "live" or target.listing_id != final_url.listing_id:
        raise ListingImportError("source_identity_mismatch")
    raw = extract_listing_fields(html, target=final_url, strict=True,
                                 description_allowed=description_allowed, photo_hosts=photo_hosts)
    price = parse_price(raw["price"])
    if price is None or raw["_price_invalid"]:
        raise ListingImportError("missing_price")
    status, description = seller_text(raw.get("description"), description_allowed)
    photos = list(raw["image_urls"])
    instant = fetched_at if fetched_at is not None else datetime.now(timezone.utc)
    if instant.utcoffset() is None:
        raise ListingImportError("source_invalid_response")
    try:
        snapshot = ListingSnapshot(
            source=target.source, listing_id=target.listing_id, listing_url=target.canonical_url,
            fetched_at=instant.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
            brand=text_field(raw["brand"], 200), model=text_field(raw["model"], 200), price=price,
            image_urls=photos, image_url=next(iter(photos), None), market_valuation=raw["market_valuation"],
            description_status=status, description=description,
            characteristics=OriginalCharacteristics(
                year=integer(raw["year"], 1000, 9999), city=text_field(raw["city"], 200),
                mileage_km=parse_mileage(raw["mileage_km"], maximum=1_000_000_000),
                owner_count=integer(raw.get("owner_count"), 0, 10_000),
                body_type=text_field(raw.get("body_type")), trim=text_field(raw["trim"]),
                sunroof=None, steering_side=_STEERING.get((text_field(raw.get("steering_side")) or "").lower()),
                fuel_type=text_field(raw["fuel_type"]), engine_volume_l=engine_volume(raw["engine_volume_l"]),
                power_hp=parse_power(raw["power_hp"], maximum=100_000),
                transmission=text_field(raw["transmission"]), drive_type=text_field(raw["drive_type"]),
            ),
        )
        return SnapshotEnvelope(provider_mode="live", target=target, listing=snapshot)
    except ValidationError:
        raise ListingImportError("source_invalid_response") from None


def canonicalize_live(url: str, hosts: HostAllowlist) -> dict:
    try:
        target = validate_live_url(url, hosts)
        return CanonicalListing(provider_mode="live", listing_id=target.listing_id,
                                canonical_url=target.canonical).model_dump(mode="json")
    except ListingImportError as error:
        return ImportFailure.from_error(error).as_dict()


class LiveParser:
    def __init__(
        self,
        hosts: HostAllowlist,
        fetch_html: Callable[[ListingUrl], HttpResponse],
        *,
        redirects: tuple[str, ...] = (),
        description_allowed: bool = False,
        photo_hosts: HostAllowlist | None = None,
    ):
        self.check_hosts(hosts, redirects, photo_hosts)
        self.hosts = hosts
        self.redirects = redirects
        self._fetch_html = fetch_html
        self._description_allowed = description_allowed
        self._photo_hosts = photo_hosts

    @staticmethod
    def check_hosts(hosts, redirects, photo_hosts):
        drom_scope = HostAllowlist(("*.drom.ru",))
        if any(host not in drom_scope for host in (*hosts.entries, *redirects)):
            raise ValueError("Expected exact Drom listing hosts")
        if photo_hosts and any(host.startswith("*.") for host in photo_hosts.entries):
            raise ValueError("Expected exact photo hosts")

    def canonicalize(self, url: str) -> dict:
        return canonicalize_live(url, self.hosts)

    def fetch_normalized(self, target: dict) -> dict:
        try:
            canonical = CanonicalListing.model_validate(target)
            requested = validate_live_url(canonical.canonical_url, self.hosts)
            if canonical.provider_mode != "live" or canonical.listing_id != requested.listing_id or (
                canonical.canonical_url != requested.canonical
            ):
                raise ListingImportError("source_identity_mismatch")
            response = self._fetch_html(requested)
            if response.status != 200:
                raise ListingImportError("source_invalid_response")
            try:
                final = validate_live_url(response.url.canonical, HostAllowlist((requested.host, *self.redirects)))
            except ListingImportError:
                raise ListingImportError("source_identity_mismatch") from None
            if final.listing_id != requested.listing_id:
                raise ListingImportError("source_identity_mismatch")
            html = decode_html(response.body, declared_charset(response.headers.get("content-type", "")))
            return snapshot_from_html(html, canonical, final, description_allowed=self._description_allowed,
                                      photo_hosts=self._photo_hosts).model_dump(mode="json")
        except ListingImportError as error:
            return ImportFailure.from_error(error).as_dict()
        except (ValidationError, ArithmeticError, RecursionError):
            return ImportFailure(code="source_invalid_response").as_dict()
