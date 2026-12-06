"""Synthetic pages exercise the live Parser–Core contract without network access."""

import json
import re
from pathlib import Path

import pytest
from jsonschema import Draft4Validator, FormatChecker

from app.services.listings import html_parser
from app.services.listings.live_parser import LiveParser, seller_text
from app.services.listings.safe_http import HttpResponse
from app.services.listings.urls import HostAllowlist, validate_live_url

SAMPLES = Path(__file__).with_name("samples")
SHARED = Path(__file__).resolve().parents[3] / "shared"
HYBRID = "https://auto.drom.ru/example-city/example/hybrid/990100001.html"
ELECTRIC = "https://auto.drom.ru/example/electric/990100002.html"
HOSTS = HostAllowlist(("auto.drom.ru",))
PHOTOS = HostAllowlist(("photo.example.org",))
SCHEMA = json.loads((SHARED / "parser-core.schema.json").read_text())


def validate(definition, value):
    Draft4Validator(SCHEMA | {"$ref": f"#/definitions/{definition}"},
                    format_checker=FormatChecker()).validate(value)


def fixture(name):
    return (SAMPLES / f"synthetic_live_{name}.html").read_text(encoding="utf-8")


def parser(body, *, policy=True, final=None):
    if isinstance(body, str):
        body = body.encode()

    def fetch(url):
        return HttpResponse(validate_live_url(final, HOSTS) if final else url, 200, {}, body)

    return LiveParser(HOSTS, fetch, description_allowed=policy, photo_hosts=PHOTOS if policy else None)


def test_hybrid_with_all_supported_characteristics():
    module = parser(fixture("hybrid"))
    target = module.canonicalize(HYBRID + "?ref=example#top")
    validate("CanonicalResult", target)
    assert target["canonical_url"] == HYBRID
    envelope = module.fetch_normalized(target)
    validate("NormalizeResult", envelope)
    expected_photos = ["https://photo.example.org/first.jpg"]
    listing = envelope["listing"]
    assert listing["price"] == 1_200_000
    assert listing["brand"] == "Example" and listing["model"] == "Hybrid"
    assert listing["image_urls"] == expected_photos
    assert listing["image_url"] == expected_photos[0]
    assert listing["market_valuation"] is None
    assert listing["description_status"] == "available"
    assert listing["description"] == "Первый абзац с выделением.\n\nВторой абзац."
    assert listing["fetched_at"].endswith("Z")
    assert listing["characteristics"] == {
        "year": 2021, "city": "Примерск", "mileage_km": 47_000, "owner_count": None,
        "body_type": "универсал", "trim": "Городская", "sunroof": None, "steering_side": "left",
        "fuel_type": "бензин, гибрид", "engine_volume_l": 1.835, "power_hp": 115,
        "transmission": "вариатор", "drive_type": "передний",
    }


@pytest.mark.parametrize(("source", "expected"), [
    ("gallery", "first.jpg"),
    ("json_ld", "search.jpg"),
    ("og", "social.jpg"),
])
def test_primary_photo_keeps_priority_skips_invalid_urls_and_stops_validation(monkeypatch, source, expected):
    html = fixture("hybrid").replace(
        "</head>", '<meta property="og:image" content="https://photo.example.org/social.jpg">'
        '<meta property="og:image" content="https://photo.example.org/social-later.jpg"></head>',
    ).replace(
        '"image": ["https://photo.example.org/search.jpg"],',
        '"image": [{"url":"https://photo.example.org/private.jpg?token=synthetic",'
        '"contentUrl":"https://photo.example.org/search.jpg"}, "https://photo.example.org/search-later.jpg"],',
    )
    if source != "gallery":
        # A second gallery makes the visible gallery ambiguous, as before.
        html = html.replace("</body>", '<div data-ftid="bull-page_bull-gallery_thumbnails"></div></body>')
    if source == "og":
        html = html.replace("https://photo.example.org/search", "https://photo.example.org.evil.test/search")
    else:
        html = html.replace(
            'href="https://off-policy.example.org/ignore.jpg"',
            'href="https://user@photo.example.org/ignore.jpg"',
        ).replace(
            '<a data-ga-stats-name="gallery-thumbnail" href="https://photo.example.org/first.jpg">',
            '<a data-ga-stats-name="gallery-thumbnail" href="https://photo.example.org:443/port.jpg"></a>'
            '<a data-ga-stats-name="gallery-thumbnail" href="https://photo.example.org/signed.jpg?x=y"></a>'
            '<a data-ga-stats-name="gallery-thumbnail" href="https://photo.example.org/first.jpg">',
        )

    validated = []
    normalize = html_parser.https_url

    def track(value, **kwargs):
        validated.append(value)
        return normalize(value, **kwargs)

    monkeypatch.setattr(html_parser, "https_url", track)
    module = parser(html)
    listing = module.fetch_normalized(module.canonicalize(HYBRID))["listing"]
    assert listing["image_url"] == f"https://photo.example.org/{expected}"
    assert listing["image_urls"] == [listing["image_url"]]
    assert validated[-1] == listing["image_url"]
    assert "https://photo.example.org/second.jpg" not in validated
    assert "https://photo.example.org/search-later.jpg" not in validated
    assert "https://photo.example.org/social-later.jpg" not in validated


def test_sparse_electric_cp1251_ignores_second_car_and_preserves_zero():
    module = parser(fixture("electric").encode("cp1251", errors="xmlcharrefreplace"))
    result = module.fetch_normalized(module.canonicalize(ELECTRIC))
    validate("NormalizeResult", result)
    listing = result["listing"]
    assert listing["price"] == 2_100_000
    assert listing["description_status"] == "absent"
    assert listing["description"] is None
    assert listing["image_urls"] == []
    assert listing["image_url"] is None
    ch = listing["characteristics"]
    assert ch["mileage_km"] == ch["owner_count"] == 0
    assert ch["power_hp"] == 95
    assert ch["engine_volume_l"] is ch["trim"] is ch["city"] is None
    assert ch["fuel_type"] == "электро" and ch["steering_side"] == "right"


@pytest.mark.parametrize(("suffix", "expected"), [
    ("https://outside.example/example/hybrid/990100001.html", "unsupported_source"),
    (HYBRID.replace("https:", "http:"), "invalid_url"),
    (HYBRID.replace("auto.", "user@auto."), "invalid_url"),
    (HYBRID.replace(".ru/", ".ru:443/"), "invalid_url"),
    (HYBRID.replace(".ru/", ".ru:/"), "invalid_url"),
    (HYBRID.replace("/example-city/", "/../"), "invalid_url"),
    (HYBRID.replace("990100001", "090100001"), "invalid_url"),
    (HYBRID.replace("990100001", "９９０１００００１"), "invalid_url"),
    ("https://auto.drom.ru/demo/example/990100001.html", "invalid_url"),
])
def test_bad_live_urls_are_typed_and_never_fetch(suffix, expected):
    def forbidden(*args):
        pytest.fail("Canonicalization must be offline")

    module = LiveParser(HOSTS, forbidden)
    result = module.canonicalize(suffix)
    validate("CanonicalResult", result)
    assert result == {"kind": "failure", "code": expected}


@pytest.mark.parametrize(("transform", "code"), [
    (lambda x: x.replace('"url": "' + HYBRID, '"url": "' + ELECTRIC), "source_identity_mismatch"),
    (lambda x: x.replace('property="og:url" content="' + HYBRID,
                         'property="og:url" content="' + ELECTRIC), "source_identity_mismatch"),
    (lambda x: x.replace('"price": "1200000",', '').replace('1 200 000 ₽', 'по запросу'), "missing_price"),
    (lambda x: x.replace('"RUB"', '"USD"'), "missing_price"),
    (lambda x: x.replace('1 200 000 ₽', '2 200 000 ₽'), "missing_price"),
    (lambda x: x.replace('InStock', 'OutOfStock'), "listing_unavailable"),
    (lambda x: x.replace('<body>', '<body><div data-ftid="prevent_sold_archived-title">Объявление в архиве</div>'),
     "listing_unavailable"),
    (lambda x: x.replace('"name": "Example"', '"name": " "'), "source_invalid_response"),
])
def test_html_typed_failures(transform, code):
    module = parser(transform(fixture("hybrid")))
    result = module.fetch_normalized(module.canonicalize(HYBRID))
    validate("NormalizeResult", result)
    assert result == {"kind": "failure", "code": code}


def test_final_identity_must_match_requested_target():
    module = parser(fixture("hybrid"), final=ELECTRIC)
    assert module.fetch_normalized(module.canonicalize(HYBRID))["code"] == "source_identity_mismatch"


def test_rejects_unconfirmed_media_and_text_policy():
    module = parser(fixture("hybrid"), policy=False)
    listing = module.fetch_normalized(module.canonicalize(HYBRID))["listing"]
    assert listing["description_status"] == "unavailable"
    assert listing["description"] is None
    assert listing["image_url"] is None and listing["image_urls"] == []


@pytest.mark.parametrize("encoding", ["utf-8", "cp1251"])
def test_dealer_description_preserves_promotion_unicode_and_paragraphs(encoding):
    seller = (
        "Услуги автосалона: автокредит и доставка. "
        "<b>Синтетическая &amp; безопасная строка</b> &#128663; 🚗\u200d<br><br>"
        "<p>Документы &#9733; \x01и осмотр.</p>"
        "Телефон +7 (000) 000-00-00<br>Сайт https://contact.invalid/offers<br>"
        + "Дополнительные условия. " * 120
    )
    html = fixture("hybrid").replace("Второй абзац.", seller).replace(
        "</body>", "<div>СТОРОННЯЯ РЕКЛАМА. Не относится к описанию.</div></body>",
    )
    if encoding == "cp1251":
        html = html.replace('charset="UTF-8"', 'charset="windows-1251"')
    module = parser(html.encode(encoding, errors="xmlcharrefreplace"))
    listing = module.fetch_normalized(module.canonicalize(HYBRID))["listing"]
    assert listing["description_status"] == "available"
    description = listing["description"]
    assert "Услуги автосалона: автокредит и доставка. Синтетическая & безопасная строка 🚗 🚗\u200d\n\n" in description
    assert "Документы ★ и осмотр." in description
    assert "\x01" not in description
    assert "Телефон [контакт скрыт]\nСайт [контакт скрыт]\n" in description
    assert "contact.invalid" not in description and "000-00-00" not in description
    assert "СТОРОННЯЯ РЕКЛАМА" not in description
    assert description.endswith("Дополнительные условия. " * 119 + "Дополнительные условия.")


@pytest.mark.parametrize(("html", "status"), [
    (fixture("hybrid").replace('data-ftid="info-full"', 'data-ftid="changed-layout"'), "unavailable"),
    (fixture("hybrid").replace(
        'Первый абзац с <strong>выделением</strong>.<br><br>Второй абзац.',
        'example@contact.invalid',
    ), "unavailable"),
])
def test_unrecognized_or_contact_only_description_is_unavailable(html, status):
    module = parser(html)
    listing = module.fetch_normalized(module.canonicalize(HYBRID))["listing"]
    assert listing["description_status"] == status and listing["description"] is None


def test_seller_text_rejoins_surrogate_pair_and_discards_isolated_surrogate():
    status, description = seller_text("Текст \ud83d\ude97, осмотр \ud800.", True)
    assert (status, description) == ("available", "Текст 🚗, осмотр .")

@pytest.mark.parametrize(("html", "code"), [
    ("<html><title>Доступ ограничен</title></html>", "source_forbidden"),
    ("<html><h1>Объявление удалено</h1></html>", "listing_unavailable"),
    ("<html><script>const captcha = true</script><h1>Другая страница</h1></html>",
     "source_invalid_response"),
])
def test_distinguishes_unavailable_blocked_and_unrecognized_pages(html, code):
    module = parser(html)
    assert module.fetch_normalized(module.canonicalize(HYBRID))["code"] == code


def rated_hybrid(**changes):
    constants = {"bullId": 990100001, "currency": 1, "price": 1200000} | changes.pop("constants", {})
    deal = {"price": 1200000, "hasGoodDeal": True, "dealType": 5, "marketPrice": 1300000} | changes
    state = {"priceWidgetData": {"constants": constants, "goodDealConfig": deal}}
    script = f'<script type="application/json" data-drom-module="bull-page">{json.dumps(state)}</script>'
    badge = '<div data-ga-stats-name="good_deal_mark">отличная цена</div>'
    return fixture("hybrid").replace("</head>", script + "</head>").replace(
        '<table data-ftid="bulletin-specifications">', badge + '<table data-ftid="bulletin-specifications">'
    )


@pytest.mark.parametrize(("badge", "deal_type"), [
    ("отличная цена", 5),
    ("хорошая цена", 4),
    ("нормальная цена", 3),
    ("высокая цена", 2),
    ("неизвестная категория", 72),
    ("изменённый текст блока", None),
    ("", None),
])
def test_market_valuation_is_independent_of_category(badge, deal_type):
    html = rated_hybrid(dealType=deal_type, hasGoodDeal=False)
    if deal_type is None:
        html = html.replace('"dealType": null, ', '')
    old_badge = '<div data-ga-stats-name="good_deal_mark">отличная цена</div>'
    html = html.replace(old_badge, f'<div>{badge}</div>' if badge else "")
    module = parser(html)
    result = module.fetch_normalized(module.canonicalize(HYBRID))
    validate("NormalizeResult", result)
    assert result["listing"]["market_valuation"] == 1_300_000
    assert result["listing"]["price"] == 1_200_000


@pytest.mark.parametrize(("html", "expected"), [
    (fixture("hybrid"), None),
    (rated_hybrid(marketPrice=None), None),
    (rated_hybrid(marketPrice="1300000"), None),
    (rated_hybrid(marketPrice=0), None),
    (rated_hybrid(marketPrice=1_190_000), 1_190_000),
    (rated_hybrid(marketPrice=1_200_000), 1_200_000),
    (rated_hybrid(marketPrice=1_300_000.1), None),
    (rated_hybrid(marketPrice=10**12 + 1), None),
    (rated_hybrid(constants={"bullId": 990100002}), None),
    (rated_hybrid(constants={"currency": 2}), None),
    (rated_hybrid(constants={"price": 1200050}), None),
    (rated_hybrid(price=1200050), None),
    (rated_hybrid().replace('data-drom-module="bull-page"', 'data-drom-module="other"'), None),
    (rated_hybrid().replace("</head>", '<script type="application/json" data-drom-module="bull-page">{}</script></head>'),
     1_300_000),
])
def test_market_valuation_verifies_widget_and_listing(html, expected):
    module = parser(html)
    result = module.fetch_normalized(module.canonicalize(HYBRID))
    validate("NormalizeResult", result)
    assert result["listing"]["market_valuation"] == expected
    assert result["listing"]["price"] == 1_200_000


def with_price_sibling(html, markup):
    sale = '<div data-ftid="bulletin-price">1 200 000 ₽<button>Кредит от 12 000 ₽</button></div>'
    return html.replace(sale, f"<div>{sale}{markup}</div>")


@pytest.mark.parametrize(("markup", "expected"), [
    ('<div><meta itemprop="marketPrice" content="1280000"></div>', 1_280_000),
    ('<div><span>Дром оценил:</span> <b>1&nbsp;290&nbsp;000 ₽</b></div>', 1_290_000),
    ('<div><span itemprop="marketPrice">1 270 000 руб.</span></div>', 1_270_000),
    ('<div>Дром оценил 1 270 000 ₽ — 1 500 000 ₽</div>', None),
    ('<div>Кредит 1 290 000 ₽</div>', None),
    ('<div data-ftid="bulletin-credit"><span itemprop="marketPrice">1 270 000 ₽</span></div>', None),
    ('<div hidden><span>Дром оценил</span> <b>1 290 000 ₽</b></div>', None),
    ('<div>Дром оценил 1 290 000 ₽</div><div>Дром оценил 1 300 000 ₽</div>', None),
])
def test_market_valuation_markup_only_reads_verified_price_siblings(markup, expected):
    html = with_price_sibling(fixture("hybrid"), markup).replace(
        "</body>", '<aside><div>Дром оценил 9 000 000 ₽</div></aside></body>',
    )
    module = parser(html)
    listing = module.fetch_normalized(module.canonicalize(HYBRID))["listing"]
    assert listing["market_valuation"] == expected
    assert listing["price"] == 1_200_000


def test_market_valuation_conflicting_structured_and_markup_values_is_unknown():
    html = with_price_sibling(rated_hybrid(), '<div>Дром оценил 1 270 000 ₽</div>')
    module = parser(html)
    assert module.fetch_normalized(module.canonicalize(HYBRID))["listing"]["market_valuation"] is None


def test_market_valuation_conflicting_structured_values_are_unknown():
    duplicate = re.search(
        r'<script type="application/json" data-drom-module="bull-page">.*?</script>',
        rated_hybrid(marketPrice=1_270_000),
    )[0]
    module = parser(rated_hybrid().replace("</head>", duplicate + "</head>"))
    assert module.fetch_normalized(module.canonicalize(HYBRID))["listing"]["market_valuation"] is None


@pytest.mark.parametrize(("thumbnail", "selected"), [
    ('<img src="https://photo.example.org/thumb.jpg">', "thumb.jpg"),
    ('<img src="https://outside.example/ignore.jpg" srcset="https://outside.example/no.jpg 1x, https://photo.example.org/retina.jpg 2x">', "retina.jpg"),
    ('<img src="https://photo.example.org/no.jpg?query=1" srcset="https://user@photo.example.org/no.jpg 1x">', "search.jpg"),
])
def test_live_photo_uses_thumbnail_media_only_in_trusted_gallery(thumbnail, selected):
    html = re.sub(
        r'(<a data-ga-stats-name="gallery-thumbnail") href="[^"]+"', r'\1 href="https://outside.example/no.jpg"',
        fixture("hybrid"),
    )
    html = html.replace(">Первая</a>", f">{thumbnail}</a>").replace(
        "</body>", '<a data-ga-stats-name="gallery-thumbnail"><img src="https://photo.example.org/other-car.jpg"></a></body>',
    )
    module = parser(html)
    listing = module.fetch_normalized(module.canonicalize(HYBRID))["listing"]
    assert listing["image_url"] == f"https://photo.example.org/{selected}"
    assert listing["image_urls"] == [listing["image_url"]]


PHOTO_CDN_HOSTS = HostAllowlist(("s12.auto.drom.ru", "s31.auto.drom.ru", "s.auto.drom.ru"))
OG_FALLBACK = "https://s.auto.drom.ru/social.jpg"


def cdn_photo_page(gallery_host, structured_host, *, thumbnail_count=6, og_url=OG_FALLBACK):
    page = fixture("hybrid")
    thumbnails = []
    if gallery_host:
        for index in range(thumbnail_count):
            base = f"https://{gallery_host}/synthetic-{index}"
            thumbnails.append(
                f'<a data-ga-stats-name="gallery-thumbnail" href="{base}.jpg">'
                f'<img src="{base}-small.jpg" srcset="{base}-small.jpg 1x, {base}-large.jpg 2x"></a>'
            )
    page = re.sub(
        r'(<div data-ftid="bull-page_bull-gallery_thumbnails">).*?(</div>)',
        lambda match: match[1] + "\n".join(thumbnails) + match[2], page, count=1, flags=re.DOTALL,
    )
    image = f'      "image": ["https://{structured_host}/structured.jpg"],\n' if structured_host else ""
    page = page.replace('      "image": ["https://photo.example.org/search.jpg"],\n', image)
    return page.replace("</head>", f'<meta property="og:image" content="{og_url}"></head>') if og_url else page


@pytest.mark.parametrize(("gallery_host", "structured_host", "count", "expected"), [
    ("s12.auto.drom.ru", "s12.auto.drom.ru", 10, "https://s12.auto.drom.ru/synthetic-0.jpg"),
    ("s31.auto.drom.ru", "s31.auto.drom.ru", 10, "https://s31.auto.drom.ru/synthetic-0.jpg"),
    ("s31.auto.drom.ru", "s31.auto.drom.ru", 6, "https://s31.auto.drom.ru/synthetic-0.jpg"),
    ("outside.auto.drom.ru", "s31.auto.drom.ru", 6, "https://s31.auto.drom.ru/structured.jpg"),
    ("s.auto.drom.ru", "s31.auto.drom.ru", 6, "https://s31.auto.drom.ru/structured.jpg"),
    ("s31.auto.drom.ru.evil.test", "s.auto.drom.ru", 6, OG_FALLBACK),
    ("s.auto.drom.ru", "s.auto.drom.ru", 6, OG_FALLBACK),
])
def test_configured_cdn_photo_priority(gallery_host, structured_host, count, expected):
    target = validate_live_url(HYBRID, HOSTS)
    page = cdn_photo_page(gallery_host, structured_host, thumbnail_count=count)
    photo = html_parser.extract_listing_fields(page, target=target, strict=True, photo_hosts=PHOTO_CDN_HOSTS)
    assert photo["image_url"] == expected
    assert photo["image_urls"] == (expected,)


@pytest.mark.parametrize("og_url", [
    None,
    "http://s.auto.drom.ru/social.jpg",
    "https://user@s.auto.drom.ru/social.jpg",
    "https://s.auto.drom.ru:443/social.jpg",
    "https://s.auto.drom.ru/social.jpg?token=synthetic",
    "https://s.auto.drom.ru.other.example/social.jpg",
])
def test_og_only_host_cannot_supply_thumbnail_or_structured_photo(og_url):
    target = validate_live_url(HYBRID, HOSTS)
    page = cdn_photo_page("s.auto.drom.ru", "s.auto.drom.ru", og_url=og_url)
    photo = html_parser.extract_listing_fields(page, target=target, strict=True, photo_hosts=PHOTO_CDN_HOSTS)
    assert photo["image_url"] is None
    assert photo["image_urls"] == ()


@pytest.mark.parametrize("verified_page", [True, False])
def test_og_only_host_requires_configuration_and_verified_page(verified_page):
    target = validate_live_url(HYBRID, HOSTS)
    page = cdn_photo_page(None, None)
    if verified_page:
        allowed = HostAllowlist(("s12.auto.drom.ru", "s31.auto.drom.ru"))
    else:
        page = re.sub(r'\s*<(?:link rel="canonical"|meta property="og:url")[^>]*>', "", page)
        allowed = PHOTO_CDN_HOSTS
    photo = html_parser.extract_listing_fields(page, target=target, strict=True, photo_hosts=allowed)
    assert photo["image_url"] is None
    assert photo["image_urls"] == ()
