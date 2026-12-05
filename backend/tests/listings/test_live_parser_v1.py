"""Synthetic pages exercise the live Parser–Core contract without network access."""

import json
from pathlib import Path

import pytest
from jsonschema import Draft4Validator, FormatChecker

from app.services.listings import html_parser
from app.services.listings.live_parser import LiveParser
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


def test_seller_text_with_contact_is_omitted():
    module = parser(fixture("hybrid").replace("Второй абзац.", "example@contact.invalid"))
    listing = module.fetch_normalized(module.canonicalize(HYBRID))["listing"]
    assert listing["description_status"] == "unavailable" and listing["description"] is None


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


@pytest.mark.parametrize(("html", "expected"), [
    (rated_hybrid(), 1300000),
    (fixture("hybrid"), None),
    (rated_hybrid().replace("отличная цена", "без оценки"), None),
    (rated_hybrid(dealType=9).replace("отличная цена", "без оценки"), None),
    (rated_hybrid(dealType=3).replace("отличная цена", "нормальная цена"), None),
    (rated_hybrid(dealType=4).replace("отличная цена", "хорошая цена"), None),
    (rated_hybrid(dealType=3), None),
    (rated_hybrid(hasGoodDeal=False), None),
    (rated_hybrid(marketPrice=None), None),
    (rated_hybrid(marketPrice="1300000"), None),
    (rated_hybrid(marketPrice=0), None),
    (rated_hybrid(marketPrice=1190000), None),
    (rated_hybrid(marketPrice=1300000.1), None),
    (rated_hybrid(marketPrice=10**12 + 1), None),
    (rated_hybrid(constants={"bullId": 990100002}), None),
    (rated_hybrid(constants={"currency": 2}), None),
    (rated_hybrid(constants={"price": 1200050}), None),
    (rated_hybrid(price=1200050), None),
    (rated_hybrid().replace('data-drom-module="bull-page"', 'data-drom-module="other"'), None),
    (rated_hybrid().replace('data-ga-stats-name="good_deal_mark"', 'data-ga-stats-name="other"'), None),
    (rated_hybrid().replace("</head>", '<script type="application/json" data-drom-module="bull-page">{}</script></head>'),
     None),
])
def test_market_valuation_requires_confirmed_widget_and_listing(html, expected):
    module = parser(html)
    result = module.fetch_normalized(module.canonicalize(HYBRID))
    validate("NormalizeResult", result)
    assert result["listing"]["market_valuation"] == expected
    assert result["listing"]["price"] == 1200000
