"""Decode bounded HTML using its BOM, transport header or document declaration."""

import re
from html.parser import HTMLParser

from .errors import ListingImportError

_SUPPORTED = {
    "utf-8": "utf-8", "utf8": "utf-8", "utf-8-sig": "utf-8-sig",
    "windows-1251": "cp1251", "cp1251": "cp1251", "win-1251": "cp1251",
}
_CHARSET = re.compile(r"""(?:^|;)\s*charset\s*=\s*['"]?([a-z0-9_-]+)""", re.I)


def declared_charset(header: str) -> str | None:
    match = _CHARSET.search(header)
    return match[1] if match else None


class _Charset(HTMLParser):
    def __init__(self):
        super().__init__()
        self.charset = None

    def handle_starttag(self, tag, attrs):
        if tag != "meta" or self.charset is not None:
            return
        attrs = dict(attrs)
        self.charset = attrs.get("charset")
        if not self.charset and (attrs.get("http-equiv") or "").lower() == "content-type":
            self.charset = declared_charset(attrs.get("content") or "")


def decode_html(body: bytes, transport_charset: str | None = None) -> str:
    if body.startswith(b"\xef\xbb\xbf"):
        encodings = ("utf-8-sig",)
    else:
        meta = _Charset()
        meta.feed(body[:8192].decode("latin-1"))
        encodings = dict.fromkeys(
            encoding for name in (transport_charset, meta.charset, "utf-8")
            if name and (encoding := _SUPPORTED.get(name.strip().lower()))
        )
    for encoding in encodings:
        try:
            return body.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ListingImportError("source_invalid_response", "Неподдерживаемая кодировка HTML")
