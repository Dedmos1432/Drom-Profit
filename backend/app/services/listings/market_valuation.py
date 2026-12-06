"""Read the market-price widget for the identity-checked listing."""

import json
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser

from .normalize import parse_price
from .urls import ListingUrl

_RUBLES = r"(?:[0-9]+|[0-9]{1,3}(?: [0-9]{3})+) ?(?:₽|руб\.?)"
_LABELED_AMOUNT = re.compile(rf"Дром оценил\s*:?\s*({_RUBLES})", re.IGNORECASE)
_MARKED_AMOUNT = re.compile(rf"(?:[0-9]+|{_RUBLES})", re.IGNORECASE)
_MARKET_MARKUP = re.compile(r"""оценил|itemprop\s*=\s*['"]?marketPrice\b""", re.IGNORECASE)
_VOID_TAGS = frozenset(("area", "base", "br", "col", "embed", "hr", "img", "input",
                        "link", "meta", "param", "source", "track", "wbr"))
_HIDDEN_TAGS = frozenset(("script", "style", "template", "noscript"))
_OTHER_BLOCKS = frozenset(("bulletin-description", "bulletin-credit",
                           "other_dealer_bulls_block", "widgetReviews"))
_TEXT_LIMIT = 160
_MAX_DEPTH = 96


def _structured_prices(blocks: list[str], target: ListingUrl, listing_price: int):
    for block in blocks:
        try:
            widget = json.loads(block)["priceWidgetData"]
            constants = widget["constants"]
            deal = widget["goodDealConfig"]
            listing_id = constants["bullId"]
            currency = constants["currency"]
            prices = constants["price"], deal["price"]
            amount = deal["marketPrice"]
        except (ValueError, KeyError, TypeError, RecursionError):
            continue
        if (
            type(listing_id) is int and str(listing_id) == target.listing_id
            and type(currency) is int and currency == 1
            and all(type(price) is int and price == listing_price for price in prices)
            and type(amount) is int and (value := parse_price(amount)) is not None
        ):
            yield value


@dataclass
class _Element:
    tag: str
    sale_price: bool
    marked: bool
    content: str | None
    hidden: bool
    text: str | None = ""
    semantic: set[int] = field(default_factory=set)
    siblings: set[int] = field(default_factory=set)
    sale_children: int = 0

    def append(self, text: str | None):
        if self.text is not None:
            self.text = (f"{self.text} {text}".strip()
                         if text is not None and len(self.text) + len(text) < _TEXT_LIMIT else None)


class _PriceMarkup(HTMLParser):
    """Only trust short market-price blocks beside the listing's sale price."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack: list[_Element] = []
        self.prices: set[int] = set()
        self.sale_blocks = 0
        self.depth_exceeded = False

    def handle_starttag(self, tag, attrs):
        if len(self.stack) >= _MAX_DEPTH:
            self.depth_exceeded = True
            return
        values = dict(attrs)
        marker = values.get("data-ftid")
        hidden = (
            (self.stack and self.stack[-1].hidden) or tag in _HIDDEN_TAGS
            or "hidden" in values or values.get("aria-hidden") == "true" or marker in _OTHER_BLOCKS
        )
        sale_price = not hidden and marker == "bulletin-price"
        self.sale_blocks += sale_price
        node = _Element(tag, sale_price, values.get("itemprop") == "marketPrice",
                        values.get("content"), bool(hidden))
        self.stack.append(node)
        if tag in _VOID_TAGS:
            self._close_element()

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in _VOID_TAGS:
            self.handle_endtag(tag)

    def handle_data(self, data):
        if self.stack and not self.stack[-1].hidden:
            self.stack[-1].append(" ".join(data.split()))

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index].tag == tag:
                while len(self.stack) > index:
                    self._close_element()
                return

    def _close_element(self):
        node = self.stack.pop()
        if node.hidden:
            return
        if node.sale_children == 1 and len(self.prices) < 2:
            self.prices.update(node.siblings)
        if not self.stack:
            return
        parent = self.stack[-1]
        if node.sale_price:
            parent.sale_children += 1
            return
        parent.append(node.text)
        if node.text is None:
            return
        if node.marked:
            amount = " ".join((node.content or node.text).split())
            if _MARKED_AMOUNT.fullmatch(amount) and (value := parse_price(amount)) is not None:
                node.semantic.add(value)
        if len(parent.semantic) < 2:
            parent.semantic.update(node.semantic)
        if len(parent.siblings) < 2:
            parent.siblings.update(node.semantic)
            if (match := _LABELED_AMOUNT.fullmatch(node.text)) and (value := parse_price(match[1])) is not None:
                parent.siblings.add(value)


def extract_market_valuation(
    html: str, blocks: list[str], target: ListingUrl, listing_price: int | None,
) -> int | None:
    if listing_price is None:
        return None
    prices = set(_structured_prices(blocks, target, listing_price))
    if _MARKET_MARKUP.search(html):
        markup = _PriceMarkup()
        markup.feed(html)
        markup.close()
        if markup.sale_blocks == 1 and not markup.depth_exceeded:
            prices.update(markup.prices)
    return next(iter(prices)) if len(prices) == 1 else None
