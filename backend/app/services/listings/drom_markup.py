"""Visible fields and gallery scoped to the matching Drom bulletin page."""

from collections.abc import Callable
from html.parser import HTMLParser

from .normalize import clean_text


_SPEC_FIELDS = {
    "specification-year": "year",
    "specification-owners": "owner_count",
    "specification-frametype": "body_type",
    "specification-wheel": "steering_side",
    "specification-engine": "engine",
    "specification-power": "power_hp",
    "specification-mileage": "mileage_km",
    "specification-drive": "drive_type",
    "specification-transmission": "transmission",
    "specification-complectation": "trim",
}


class DromPageMarkup(HTMLParser):
    def __init__(
        self, *, description_allowed: bool = False,
        primary_image: Callable[[str], str | None] | None = None,
    ) -> None:
        super().__init__(convert_charrefs=True)
        self._images: list[str] = []
        self._primary_image = primary_image
        self._galleries_seen = self._tables_seen = 0
        self._values: dict[str, set[str]] = {}
        self._specs = self._description = self._city = self._gallery = 0
        self._row: str | None = None
        self._capture: tuple[str, str] | None = None
        self._value_depth = self._hidden = 0
        self._text: list[str] = []
        self._description_allowed = description_allowed
        self._full_description = 0
        self._seller_blocks: list[str] = []
        self._deal_badges = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        marker = values.get("data-ftid")
        if tag == "table" and (self._specs or marker == "bulletin-specifications"):
            if not self._specs:
                self._tables_seen += 1
            self._specs += 1
        elif tag == "tr" and self._specs == 1:
            self._row = _SPEC_FIELDS.get(marker or "")

        if tag == "div":
            if self._full_description or (
                self._description and self._description_allowed and marker == "info-full"
            ):
                self._full_description += 1
            if self._description or marker == "bulletin-description":
                self._description += 1
            if self._city or (self._description and marker == "city"):
                self._city += 1
            if self._gallery or marker == "bull-page_bull-gallery_thumbnails":
                if not self._gallery:
                    self._galleries_seen += 1
                self._gallery += 1
        if tag == "a" and self._gallery and values.get("data-ga-stats-name") == "gallery-thumbnail":
            href = values.get("href")
            if href:
                if self._primary_image is None:
                    self._images.append(href)
                elif self._galleries_seen == 1 and not self._images:
                    if image := self._primary_image(href):
                        self._images.append(image)

        if self._capture:
            if self._capture[1] == "seller" and not self._hidden and tag in {"br", "p", "div", "li"}:
                self._text.append("\n")
            if tag == self._capture[0]:
                self._value_depth += 1
            if tag in {"style", "script", "button", "template", "noscript"}:
                self._hidden += 1
        elif marker in {"bulletin-price", "prevent_sold_archived-title"}:
            self._capture = (tag, "price" if marker == "bulletin-price" else "archived")
            self._value_depth = 1
        elif values.get("data-ga-stats-name") == "good_deal_mark":
            self._deal_badges += 1
            self._capture = (tag, "deal_badge")
            self._value_depth = 1
        elif marker == "value":
            if tag == "td" and self._specs == 1 and self._row:
                self._capture = (tag, self._row)
            elif tag == "span" and self._city:
                self._capture = (tag, "city")
            elif tag == "span" and self._full_description:
                self._capture = (tag, "seller")
            if self._capture:
                self._value_depth = 1

    def handle_endtag(self, tag: str) -> None:
        if self._capture:
            if tag in {"style", "script", "button", "template", "noscript"} and self._hidden:
                self._hidden -= 1
            if self._capture[1] == "seller" and not self._hidden and tag in {"p", "div", "li"}:
                self._text.append("\n")
            if tag == self._capture[0]:
                self._value_depth -= 1
                if self._value_depth == 0:
                    field = self._capture[1]
                    value = clean_text("".join(self._text), 500) if field != "seller" else None
                    if field == "power_hp" and value:
                        value = value.rstrip(", ")
                    if field == "seller":
                        self._seller_blocks.append("".join(self._text).replace("\r\n", "\n").replace("\r", "\n"))
                    elif value:
                        self._values.setdefault(field, set()).add(value)
                    self._capture = None
                    self._hidden = 0
                    self._text.clear()

        if tag == "table" and self._specs:
            self._specs -= 1
            if not self._specs:
                self._row = None
        elif tag == "tr" and self._specs == 1:
            self._row = None
        elif tag == "div":
            if self._full_description:
                self._full_description -= 1
            if self._description:
                self._description -= 1
            if self._city:
                self._city -= 1
            if self._gallery:
                self._gallery -= 1

    def handle_data(self, data: str) -> None:
        if self._capture and not self._hidden:
            self._text.append(data)

    @property
    def prices(self) -> set[str]:
        return self._values.get("price", set())

    @property
    def images(self) -> list[str]:
        return self._images if self._galleries_seen == 1 else []

    def value(self, field: str) -> str | None:
        if field != "city" and self._tables_seen != 1:
            return None
        values = self._values.get(field)
        return next(iter(values)) if values and len(values) == 1 else None

    @property
    def seller_description(self) -> str | None:
        return self._seller_blocks[0] if len(self._seller_blocks) == 1 else None

    @property
    def archived(self) -> bool:
        return bool(self._values.get("archived"))

    @property
    def deal_badge(self) -> str | None:
        badges = self._values.get("deal_badge")
        return next(iter(badges)) if self._deal_badges == 1 and badges else None
