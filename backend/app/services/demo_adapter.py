"""Offline Parser–Core adapter. Only approved synthetic records enter this index."""
import json
import re
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from typing import Protocol
from urllib.parse import urlsplit

from pydantic import ValidationError

from ..errors import APIError
from ..wire import ListingSnapshot

SHARED = Path(__file__).resolve().parents[3] / "shared"


class Parser(Protocol):
    def canonicalize(self, url: str) -> dict: ...
    def fetch_normalized(self, target: dict) -> dict: ...


def invalid_response():
    return APIError(502, "source_invalid_response", "Некорректный снимок объявления")


def checked_snapshot(target, result):
    if (result.get("target") != target or result.get("provider_mode") != target["provider_mode"]):
        raise APIError(502, "source_identity_mismatch", "Не совпала идентичность объявления")
    if result.get("kind") != "snapshot":
        raise invalid_response()
    listing = result.get("listing")
    if not isinstance(listing, dict):
        raise invalid_response()
    if type(listing.get("price")) is not int or not 1 <= listing["price"] <= 10**12:
        raise APIError(422, "missing_price", "Не удалось получить цену объявления")
    try:
        snapshot = ListingSnapshot.model_validate(listing)
        datetime.fromisoformat(snapshot.fetched_at)
    except (ValidationError, ValueError):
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
    return snapshot.model_dump()


class DemoParser:
    def __init__(self):
        records = json.loads((SHARED / "fixtures/import-snapshots.json").read_text())
        self.index = {(r["listing_id"], r["listing_url"]): r for r in records}

    def canonicalize(self, url):
        invalid = APIError(400, "invalid_url", "Проверьте ссылку на объявление")
        if not url.isascii() or any(ord(c) <= 32 or ord(c) == 127 for c in url) or "\\" in url:
            raise invalid
        try:
            parts = urlsplit(url)
            host = parts.hostname
        except ValueError:
            raise invalid from None
        if not host or parts.scheme not in ("https", "http") or parts.netloc.lower() != host:
            raise invalid
        if host != "auto.drom.ru":
            raise APIError(400, "unsupported_source", "Источник не поддерживается")
        match = re.fullmatch(r"/demo/([1-9][0-9]{3,11})\.html", parts.path)
        if parts.scheme != "https" or not match:
            raise invalid
        return {"source": "drom", "provider_mode": "demo", "listing_id": match[1],
                "canonical_url": f"https://{host}{parts.path}"}

    def fetch_normalized(self, target):
        listing = self.index.get((target["listing_id"], target["canonical_url"]))
        if listing is None:
            raise APIError(404, "listing_unavailable", "Объявление недоступно")
        return {"kind": "snapshot", "provider_mode": "demo", "target": target,
                "listing": deepcopy(listing)}


class ImportAdapter:
    def __init__(self, parser: Parser, mode: str):
        self.parser = parser
        self.mode = mode

    def canonicalize(self, url):
        if self.mode != "demo":
            raise APIError(503, "source_unavailable", "Внешний импорт временно недоступен")
        return self.parser.canonicalize(url)

    def snapshot(self, target):
        return checked_snapshot(target, self.parser.fetch_normalized(target))
