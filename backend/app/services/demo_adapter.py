"""Offline Parser–Core adapter. Only approved synthetic records enter this index."""
import json
import re
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from typing import Protocol
from urllib.parse import urlsplit

from pydantic import ValidationError

from ..domain import DomainError, measurement
from ..errors import APIError
from ..formats import validate_image_reference, validate_timestamp, validate_uri
from ..redis_connection import CacheUnavailable
from ..wire import ListingSnapshot

SHARED = Path(__file__).resolve().parents[3] / "shared"
PARSER_STATUS = json.loads((SHARED / "parser-core.schema.json").read_text())["x-http-error-mapping"]
CANONICAL_FAILURES = {"invalid_url", "unsupported_source"}
DEMO_ALIASES = json.loads((SHARED / "fixtures/demo-aliases.json").read_text(encoding="utf-8"))
_DEMO_URL = re.compile(r"/demo/([1-9][0-9]{0,11})\.html")


class Parser(Protocol):
    def canonicalize(self, url: str) -> dict: ...
    def fetch_normalized(self, target: dict) -> dict: ...


def invalid_response():
    return APIError(502, "source_invalid_response", "Некорректный снимок объявления")


def failure(code):
    return {"kind": "failure", "code": code}


def raise_failure(result, allowed):
    code = result.get("code")
    if not isinstance(code, str) or code not in allowed:
        raise invalid_response()
    if code == "source_rate_limited":
        # A public 429 needs the persisted cooldown from the future live gate.
        raise APIError(503, "source_unavailable", "Внешний импорт временно недоступен")
    if result.keys() != {"kind", "code"}:
        raise invalid_response()
    messages = {
        "unsupported_source": "Этот источник объявлений не поддерживается",
        "invalid_url": "Укажите корректную ссылку на объявление",
        "source_unavailable": "Не удалось подключиться к источнику объявления",
        "source_forbidden": "Импорт ограничен источником",
        "listing_unavailable": "Объявление недоступно или удалено",
    }
    raise APIError(PARSER_STATUS[code], code, messages.get(code, "Не удалось импортировать объявление"))


def checked_snapshot(target, result):
    if not isinstance(result, dict):
        raise invalid_response()
    if result.get("kind") == "failure":
        raise_failure(result, PARSER_STATUS)
    if result.keys() != {"kind", "target", "provider_mode", "listing"} or result.get("kind") != "snapshot":
        raise invalid_response()
    if (result.get("target") != target or result.get("provider_mode") != target["provider_mode"]):
        raise APIError(502, "source_identity_mismatch", "Не совпала идентичность объявления")
    listing = result.get("listing")
    if not isinstance(listing, dict):
        raise invalid_response()
    if type(listing.get("price")) is not int or not 1 <= listing["price"] <= 10**12:
        raise APIError(422, "missing_price", "Не удалось получить цену объявления")
    try:
        snapshot = ListingSnapshot.model_validate(listing)
        volume = listing["characteristics"]["engine_volume_l"]
        if volume is not None:
            measurement(volume, "engine_volume_l", 100, positive=True)
        validate_timestamp(snapshot.fetched_at)
        fetched_at = datetime.fromisoformat(snapshot.fetched_at)
        for url in snapshot.image_urls:
            validate_image_reference(url)
        for value in (*listing.values(), *listing["characteristics"].values()):
            if isinstance(value, str) and ("\x00" in value or re.search(r"[\ud800-\udfff]", value)):
                raise ValueError("Invalid snapshot text")
    except (DomainError, ValidationError, ValueError):
        raise invalid_response() from None
    if (snapshot.source, snapshot.listing_id, snapshot.listing_url) != (
        target["source"], target["listing_id"], target["canonical_url"]
    ):
        raise APIError(502, "source_identity_mismatch", "Не совпала идентичность объявления")
    if ((snapshot.description_status == "available") != bool((snapshot.description or "").strip())
            or (snapshot.description_status != "available" and snapshot.description is not None)
            or not snapshot.brand.strip() or not snapshot.model.strip()
            or len(set(snapshot.image_urls)) != len(snapshot.image_urls)
            or snapshot.image_url != next(iter(snapshot.image_urls), None)):
        raise invalid_response()
    return snapshot.model_dump() | {"fetched_at": fetched_at.isoformat().replace("+00:00", "Z")}


class DemoParser:
    def __init__(self):
        records = json.loads((SHARED / "fixtures/import-snapshots.json").read_text(encoding="utf-8"))
        self.index = {(r["listing_id"], r["listing_url"]): r for r in records}

    def canonicalize(self, url):
        if not url.isascii() or any(ord(c) <= 32 or ord(c) == 127 for c in url) or "\\" in url:
            return failure("invalid_url")
        try:
            parts = urlsplit(validate_uri(url))
            host = parts.hostname
        except ValueError:
            return failure("invalid_url")
        if not host or parts.scheme not in ("https", "http") or parts.netloc.lower() != host:
            return failure("invalid_url")
        if host != "auto.drom.ru":
            return failure("unsupported_source")
        match = _DEMO_URL.fullmatch(parts.path)
        if parts.scheme != "https" or not match:
            return failure("invalid_url")
        listing_id = DEMO_ALIASES.get(match[1], match[1])
        if len(listing_id) < 4:
            return failure("listing_unavailable")
        return {"source": "drom", "provider_mode": "demo", "listing_id": listing_id,
                "canonical_url": f"https://{host}/demo/{listing_id}.html"}

    def fetch_normalized(self, target):
        listing = self.index.get((target["listing_id"], target["canonical_url"]))
        if listing is None:
            return failure("listing_unavailable")
        return {"kind": "snapshot", "provider_mode": "demo", "target": target,
                "listing": deepcopy(listing)}


class ImportAdapter:
    def __init__(self, parser: Parser | None, mode: str, cache=None):
        self.parser = parser
        self.mode = mode
        self.cache = cache

    def canonicalize(self, url):
        if self.mode != "demo" or self.parser is None:
            raise APIError(503, "source_unavailable", "Внешний импорт временно недоступен")
        result = self.parser.canonicalize(url)
        if not isinstance(result, dict):
            raise invalid_response()
        if result.get("kind") == "failure":
            if result == failure("listing_unavailable"):
                raise APIError(404, "listing_unavailable", "Демонстрационное объявление не найдено")
            raise_failure(result, CANONICAL_FAILURES)
        if (result.keys() != {"listing_id", "canonical_url", "provider_mode", "source"}
                or result["provider_mode"] != self.mode or result["source"] != "drom"
                or not isinstance(result["listing_id"], str)
                or not re.fullmatch(r"[1-9][0-9]{3,11}", result["listing_id"])
                or not isinstance(result["canonical_url"], str)
                or not result["canonical_url"].startswith("https://")
                or len(result["canonical_url"]) > 2048):
            raise invalid_response()
        try:
            if not urlsplit(validate_uri(result["canonical_url"])).hostname:
                raise ValueError("Missing listing host")
        except ValueError:
            raise invalid_response() from None
        return result

    def snapshot(self, target):
        # The live adapter coordinates its own fetches with the shared egress gate.
        if self.mode != "demo" or self.parser is None or target["provider_mode"] != "demo":
            raise APIError(503, "source_unavailable", "Внешний импорт временно недоступен")
        cache = self.cache
        if cache is not None:
            try:
                cached = cache.get(target)
                if cached is not None:
                    return cached
            except CacheUnavailable:
                cache = None
        result = self.parser.fetch_normalized(target)
        if result == failure("listing_unavailable"):
            raise APIError(404, "listing_unavailable", "Демонстрационное объявление не найдено")
        snapshot = checked_snapshot(target, result)
        if cache is not None:
            try:
                cache.put(target, snapshot)
            except CacheUnavailable:
                # The local fixture remains usable if Redis fails after a miss.
                pass
        return snapshot
