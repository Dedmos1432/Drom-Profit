"""Offline extraction from identity-checked Drom HTML and structured state."""

import json
import re
from collections import deque
from decimal import Decimal, DecimalException
from functools import partial
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin, urlsplit

from .drom_markup import DromPageMarkup
from .errors import ListingImportError
from .normalize import https_url, parse_price
from .urls import HostAllowlist, ListingUrl, validate_listing_url

_VEHICLE_TYPES = {"car", "vehicle", "motorizedbicycle", "product", "individualproduct"}
_UNAVAILABLE = ("soldout", "discontinued", "outofstock")
_BLOCK_MARKERS = (
    "captcha", "are you a robot", "вы робот", "подтвердите, что вы не робот",
    "доступ ограничен", "access denied", "too many requests",
)
_DRIVE_URLS = {
    "frontwheeldriveconfiguration": "Передний",
    "rearwheeldriveconfiguration": "Задний",
    "allwheeldriveconfiguration": "Полный",
    "fourwheeldriveconfiguration": "Полный",
}
_UNAVAILABLE_TITLES = ("объявление удалено", "объявление в архиве", "объявление недоступно",
                       "объявление снято с продажи")
MAX_JSON_LD_BLOCKS = 20
MAX_JSON_LD_LENGTH = 500_000


class _Collector(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.json_ld: list[str] = []
        self.og_images: list[str] = []
        self.page_urls: list[str] = []
        self.headings: list[str] = []
        self._heading: str | None = None
        self.bull_page_blocks: list[str] = []
        self._script_kind: str | None = None
        self._buffer: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {key.lower(): (value or "") for key, value in attrs}
        if tag in {"title", "h1"}:
            self._heading = tag
        if tag == "script":
            script_type = values.get("type", "").strip().lower()
            if script_type == "application/ld+json":
                self._script_kind = "json_ld"
            elif script_type == "application/json" and values.get("data-drom-module") == "bull-page":
                self._script_kind = "bull_page"
            self._buffer = []
        elif tag == "link" and "canonical" in values.get("rel", "").lower().split():
            if values.get("href"):
                self.page_urls.append(values["href"])
        elif tag == "meta":
            key = (values.get("property") or values.get("name") or "").lower()
            if key == "og:image" and values.get("content"):
                self.og_images.append(values["content"])
            elif key == "og:url" and values.get("content"):
                self.page_urls.append(values["content"])

    def handle_endtag(self, tag: str) -> None:
        if tag == self._heading:
            self._heading = None
        if tag == "script" and self._script_kind:
            block = "".join(self._buffer)[:MAX_JSON_LD_LENGTH + 1]
            if self._script_kind == "json_ld" and len(self.json_ld) < MAX_JSON_LD_BLOCKS:
                self.json_ld.append(block)
            elif self._script_kind == "bull_page" and len(self.bull_page_blocks) < 2:
                self.bull_page_blocks.append(block)
            self._script_kind = None
            self._buffer = []

    def handle_data(self, data: str) -> None:
        if self._script_kind:
            self._buffer.append(data)
        elif self._heading:
            self.headings.append(data)


def _walk(node: Any) -> list[dict[str, Any]]:
    """Плоский список объектов JSON-LD с учетом ``@graph`` и массивов."""
    found: list[dict[str, Any]] = []
    stack = [node]
    while stack and len(found) < 200:
        item = stack.pop()
        if isinstance(item, list):
            stack.extend(item)
        elif isinstance(item, dict):
            found.append(item)
            if "@graph" in item:
                stack.append(item["@graph"])
    return found


def _types(item: dict[str, Any]) -> set[str]:
    value = item.get("@type")
    values = value if isinstance(value, list) else [value]
    return {v.rsplit("/", 1)[-1].lower() for v in values if isinstance(v, str)}


def _first(value: Any) -> Any:
    return value[0] if isinstance(value, list) and value else value


def _name(value: Any) -> Any:
    value = _first(value)
    return value.get("name") if isinstance(value, dict) else value


_MILEAGE_UNITS = {
    "kmt": "км", "km": "км", "км": "км", "километр": "км", "километры": "км",
    "тыс. км": "тыс. км", "тыс км": "тыс. км",
}
_VOLUME_UNITS = {
    "ltr": "л", "l": "л", "л": "л", "литр": "л", "литры": "л",
    "cmq": "см3", "cm3": "см3", "cm³": "см3", "см3": "см3", "см³": "см3", "cc": "см3",
}
_POWER_UNITS = {
    "bhp": "л.с.", "hp": "л.с.", "л.с.": "л.с.", "л. с.": "л.с.",
    "kwt": "кВт", "kw": "кВт", "квт": "кВт",
}


def _quantity(value: Any, units: dict[str, str]) -> str | None:
    value = _first(value)
    if isinstance(value, dict):
        declared = [value[key] for key in ("unitCode", "unitText") if value.get(key) is not None]
        amount = value.get("value")
        if declared:
            suffixes = {
                units.get(unit.strip().lower()) if isinstance(unit, str) else None
                for unit in declared
            }
            if None in suffixes or len(suffixes) != 1 or type(amount) not in (str, int, float, Decimal):
                return None
            return f"{amount} {suffixes.pop()}"
        value = amount
    # Без единицы годится только текст с собственным обозначением, которое проверит нормализатор.
    if isinstance(value, str) and any(ch.isalpha() for ch in value):
        return value
    return None


def _identity(item: dict[str, Any], target: ListingUrl) -> bool | None:
    """True — совпадение, False — явное расхождение, None — данных для сверки нет."""
    matches: list[bool] = []
    for key in ("sku", "productID"):
        value = item.get(key)
        if target.listing_id and type(value) in (str, int):
            identifier = str(value).strip()
            if identifier.isascii() and identifier.isdecimal():
                matches.append(identifier == target.listing_id)
    for key in ("url", "@id", "mainEntityOfPage"):
        value = _first(item.get(key))
        if isinstance(value, dict):
            value = value.get("url") or value.get("@id")
        if not isinstance(value, str) or not value or value.startswith("#"):
            continue
        try:
            parts = urlsplit(value)
            if parts.scheme and parts.scheme not in ("http", "https"):
                continue
            if not parts.path and not parts.netloc:
                continue
            linked = validate_listing_url(
                urljoin(target.canonical, value), HostAllowlist((target.host,))
            )
            matches.append(linked.canonical == target.canonical)
        except (ValueError, ListingImportError):
            matches.append(False)
    return all(matches) if matches else None


def _offer_identity(offer: dict[str, Any], target: ListingUrl) -> bool | None:
    signals = [_identity(offer, target)]
    offered = offer.get("itemOffered")
    if isinstance(offered, dict):
        signals.append(_identity(offered, target))
    return False if False in signals else True if True in signals else None


def _select_vehicle(
    candidates: list[dict[str, Any]], target: ListingUrl | None
) -> tuple[dict[str, Any], dict[str, Any]]:
    matched: list[tuple[dict[str, Any], dict[str, Any] | None]] = []
    for item in candidates:
        if target is None or (identity := _identity(item, target)) is True:
            matched.append((item, None))
        elif identity is None:
            try:
                offer = _offer(item, target)
            except ListingImportError:
                continue
            if _offer_identity(offer, target) is True:
                matched.append((item, offer))
    if len(matched) != 1:
        raise ListingImportError("parse_error", "автомобиль не удалось однозначно связать с объявлением")
    vehicle, offer = matched[0]
    return vehicle, _offer(vehicle, target) if offer is None else offer


def _offer(item: dict[str, Any], target: ListingUrl | None) -> dict[str, Any]:
    values = item.get("offers")
    pending = deque(values if isinstance(values, list) else [values])
    offers: list[dict[str, Any]] = []
    examined = 0
    while pending:
        examined += 1
        if examined > 200:
            raise ListingImportError("parse_error", "в объявлении слишком много предложений")
        entry = pending.popleft()
        if not isinstance(entry, dict):
            continue
        if "aggregateoffer" in _types(entry) and entry.get("offers"):
            children = entry["offers"]
            pending.extendleft(reversed(children if isinstance(children, list) else [children]))
        else:
            offers.append(entry)
    if not offers:
        if values not in (None, []):
            raise ListingImportError("parse_error", "не удалось распознать предложение")
        return {}

    if target is not None:
        identities = [_offer_identity(offer, target) for offer in offers]
        matched = [offer for offer, identity in zip(offers, identities) if identity is True]
        if matched:
            offers = matched
        elif len(offers) != 1 or identities[0] is False:
            raise ListingImportError("parse_error", "предложение не удалось связать с объявлением")
    if len(offers) != 1:
        raise ListingImportError("parse_error", "в объявлении несколько подходящих предложений")
    return offers[0]


def _offer_price(offer: dict[str, Any]) -> tuple[Any, bool]:
    candidates = [(offer.get("price"), offer.get("priceCurrency"))]
    specifications = offer.get("priceSpecification")
    if specifications is not None:
        for spec in specifications if isinstance(specifications, list) else [specifications]:
            if not isinstance(spec, dict) or spec.get("price") is None:
                return None, True
            candidates.append((spec["price"], spec.get("priceCurrency", offer.get("priceCurrency"))))
    for key in ("lowPrice", "highPrice"):
        if offer.get(key) is not None:
            candidates.append((offer[key], offer.get("priceCurrency")))

    prices = set()
    raw_price = None
    for raw, currency in candidates:
        if raw is None:
            continue
        if not isinstance(currency, str) or currency.strip().upper() not in {"RUB", "RUR"}:
            return None, True
        price = parse_price(raw)
        if price is None:
            return None, True
        if raw_price is None:
            raw_price = raw
        prices.add(price)
    if len(prices) > 1:
        return None, True
    return raw_price, False


def _accepted_image(value: Any, page_url: str | None, *, allowed: HostAllowlist | None) -> str | None:
    url = https_url(value, page_url=page_url)
    if url is not None and allowed is not None:
        parts = urlsplit(url)
        if parts.hostname not in allowed or parts.query:
            return None
    return url


def _image_urls(
    images: Any, og_images: list[str], page_url: str | None, *, allowed: HostAllowlist | None = None,
    primary_only: bool = False,
) -> tuple[str, ...]:
    """Валидные снимки в исходном порядке, с og:image как запасным источником."""
    def candidates():
        for image in images if isinstance(images, list) else [images]:
            if isinstance(image, dict):
                yield image.get("url")
                yield image.get("contentUrl")
            else:
                yield image

    def accepted(items):
        for item in items:
            if url := _accepted_image(item, page_url, allowed=allowed):
                yield url

    structured, metadata = accepted(candidates()), accepted(og_images)
    if primary_only:
        first = next(structured, None) or next(metadata, None)
        return (first,) if first else ()
    return tuple(dict.fromkeys(structured)) or tuple(dict.fromkeys(metadata))


def _city(item: dict[str, Any], offer: dict[str, Any]) -> Any:
    for holder in (offer.get("availableAtOrFrom"), offer.get("areaServed"), item.get("seller")):
        holder = _first(holder)
        if isinstance(holder, dict):
            address = _first(holder.get("address"))
            if isinstance(address, dict) and address.get("addressLocality"):
                return address["addressLocality"]
            if "city" in _types(holder) or "place" in _types(holder):
                return holder.get("name")
        elif isinstance(holder, str):
            return holder
    return None


def _drive(value: Any) -> Any:
    value = _first(value)
    if isinstance(value, str):
        key = value.rsplit("/", 1)[-1].lower()
        return _DRIVE_URLS.get(key, value)
    return value


def _transmission(value: Any) -> Any:
    value = _name(value)
    if isinstance(value, str):
        lowered = value.rsplit("/", 1)[-1].lower()
        if lowered.startswith("automatic"):
            return "Автомат"
        if lowered.startswith("manual"):
            return "Механика"
    return value


def looks_blocked(html: str) -> bool:
    sample = html[:200_000].lower()
    return any(marker in sample for marker in _BLOCK_MARKERS)


def _market_valuation(
    blocks: list[str], badge: str | None, target: ListingUrl, listing_price: int | None,
) -> int | None:
    # Only this badge/dealType pair has been correlated with an exact number on screen.
    if badge != "отличная цена" or listing_price is None or (
        len(blocks) != 1 or len(blocks[0]) > MAX_JSON_LD_LENGTH
    ):
        return None
    try:
        widget = json.loads(blocks[0])["priceWidgetData"]
        constants = widget["constants"]
        deal = widget["goodDealConfig"]
        listing_id = constants["bullId"]
        currency = constants["currency"]
        deal_type = deal["dealType"]
        amount = deal["marketPrice"]
        prices = (constants["price"], deal["price"])
    except (ValueError, KeyError, TypeError, RecursionError):
        return None
    if (
        type(listing_id) is not int or str(listing_id) != target.listing_id
        or type(currency) is not int or currency != 1
        or deal.get("hasGoodDeal") is not True or type(deal_type) is not int or deal_type != 5
        or any(type(price) is not int or price != listing_price for price in prices)
        or type(amount) is not int or amount <= listing_price
    ):
        return None
    return parse_price(amount)


def extract_listing_fields(
    html: str, *, target: ListingUrl | None = None, strict: bool = False,
    description_allowed: bool = False, photo_hosts: HostAllowlist | None = None,
) -> dict[str, Any]:
    """Возвращает «сырые» поля для ``normalize_listing``.

    Ошибки: ``source_forbidden`` для страниц CAPTCHA/блокировки,
    ``listing_unavailable`` для снятых с продажи, ``parse_error``, если
    структурированных данных автомобиля нет.
    """
    collector = _Collector()
    try:
        collector.feed(html)
        collector.close()
    except Exception:
        raise ListingImportError("parse_error", "HTML не разбирается") from None

    candidates: list[dict[str, Any]] = []
    for block in collector.json_ld:
        if len(block) > MAX_JSON_LD_LENGTH:
            continue
        try:
            data = json.loads(block, parse_float=Decimal)
        except (ValueError, DecimalException, RecursionError):
            continue
        candidates.extend(item for item in _walk(data) if _types(item) & _VEHICLE_TYPES)

    headings = " ".join(collector.headings).lower()
    if strict and any(marker in headings for marker in _BLOCK_MARKERS):
        raise ListingImportError("source_forbidden", "страница проверки или блокировки")
    if strict and any(marker in headings for marker in _UNAVAILABLE_TITLES):
        raise ListingImportError("listing_unavailable", "объявление снято с продажи")

    page_url = target.canonical if target else None
    primary_image = (
        partial(_accepted_image, page_url=page_url, allowed=photo_hosts)
        if strict and photo_hosts is not None else None
    )
    markup = DromPageMarkup(description_allowed=description_allowed, primary_image=primary_image)
    if target is not None and collector.page_urls:
        identities = [_identity({"url": url}, target) for url in collector.page_urls]
        if not all(identity is True for identity in identities):
            code = "source_identity_mismatch" if strict else "parse_error"
            raise ListingImportError(code, "канонический URL страницы относится к другому объявлению")
        markup.feed(html)
        markup.close()

    if not candidates:
        if strict and markup.archived:
            raise ListingImportError("listing_unavailable", "объявление снято с продажи")
        if not strict and looks_blocked(html):
            raise ListingImportError("source_forbidden", "страница проверки или блокировки")
        raise ListingImportError("source_invalid_response" if strict else "parse_error",
                                 "нет структурированных данных автомобиля")

    try:
        vehicle, offer = _select_vehicle(candidates, target)
    except ListingImportError as error:
        if strict and error.code == "parse_error":
            raise ListingImportError("source_identity_mismatch") from None
        raise
    availability = str(offer.get("availability") or "").rsplit("/", 1)[-1].lower()
    if availability in _UNAVAILABLE or (strict and markup.archived):
        raise ListingImportError("listing_unavailable", "объявление снято с продажи")

    price, invalid_price = _offer_price(offer)
    if markup.prices:
        visible_prices = {
            parse_price(value)
            if re.search(r"(?:₽|руб\.?|р\.?|rub)$", value, re.IGNORECASE) else None
            for value in markup.prices
        }
        if None in visible_prices or len(visible_prices) != 1:
            invalid_price = True
        elif price is None:
            price = next(iter(visible_prices))
        elif parse_price(price) not in visible_prices:
            invalid_price = True
    engine = _first(vehicle.get("vehicleEngine"))
    engine = engine if isinstance(engine, dict) else {}
    images = ()
    if not strict or primary_image is not None:
        gallery = tuple(markup.images) if strict else _image_urls(markup.images, [], page_url, allowed=photo_hosts)
        images = gallery or _image_urls(
            vehicle.get("image"), collector.og_images if not strict or collector.page_urls else [],
            page_url, allowed=photo_hosts, primary_only=strict,
        )
    fuel, _, volume = (markup.value("engine") or "").partition(",")
    if strict:
        engine_parts = [text.strip() for text in re.split(r"(?<![0-9]),|,(?![0-9])", markup.value("engine") or "")]
        volume_parts = [part for part in engine_parts if re.fullmatch(
            r"[0-9]+(?:[.,][0-9]+)?\s*(?:л\.?|l|см3|см³|cc)", part, re.I
        )]
        volume = volume_parts[0] if len(volume_parts) == 1 else ""
        fuel = ", ".join(part for part in engine_parts if part and part not in volume_parts)
    mileage = vehicle.get("mileageFromOdometer")
    displacement = engine.get("engineDisplacement")
    power = engine.get("enginePower")

    return {
        "listing_id": (target.listing_id if target else None) or vehicle.get("sku") or vehicle.get("productID"),
        "brand": _name(vehicle.get("brand")) or _name(vehicle.get("manufacturer")),
        "model": _name(vehicle.get("model")),
        "year": vehicle.get("vehicleModelDate") or vehicle.get("productionDate")
        or vehicle.get("modelDate") or markup.value("year"),
        "price": price,
        "_price_invalid": invalid_price,
        "mileage_km": _quantity(
            markup.value("mileage_km") if mileage is None else mileage, _MILEAGE_UNITS
        ),
        "trim": vehicle.get("vehicleConfiguration") or markup.value("trim"),
        "owner_count": markup.value("owner_count"),
        "body_type": markup.value("body_type"),
        "steering_side": markup.value("steering_side"),
        "description": markup.seller_description,
        "fuel_type": (fuel if strict else None) or _name(engine.get("fuelType"))
        or _name(vehicle.get("fuelType")) or fuel or None,
        "engine_volume_l": _quantity(volume if displacement is None else displacement, _VOLUME_UNITS),
        "power_hp": _quantity(markup.value("power_hp") if power is None else power, _POWER_UNITS),
        "transmission": (
            markup.value("transmission") or _name(vehicle.get("vehicleTransmission")) if strict
            else _transmission(vehicle.get("vehicleTransmission")) or markup.value("transmission")
        ),
        "drive_type": (
            markup.value("drive_type") or _name(vehicle.get("driveWheelConfiguration")) if strict
            else _drive(vehicle.get("driveWheelConfiguration")) or markup.value("drive_type")
        ),
        "city": _city(vehicle, offer) or markup.value("city"),
        "image_url": images[0] if images else None,
        "image_urls": images,
        "market_valuation": _market_valuation(collector.bull_page_blocks, markup.deal_badge, target,
                                               parse_price(price))
        if strict and target and not invalid_price and markup.prices else None,
    }
