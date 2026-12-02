"""Historical fixture-provider regressions, independent of the public v1 API."""

import asyncio
import json

import pytest

from app.services.listings import DEFAULT_FIXTURE_PATH, ListingImportError
from app.services.listings.importer import importer_from_env


SHOWCASE_PATH = DEFAULT_FIXTURE_PATH.parent / "demo-showcase.json"
SHOWCASE = json.loads(SHOWCASE_PATH.read_text("utf-8"))


def test_showcase_is_opt_in():
    importer = importer_from_env({})
    with pytest.raises(ListingImportError) as error:
        asyncio.run(importer(SHOWCASE[0]["listing_url"]))
    assert error.value.code == "listing_unavailable"


@pytest.mark.parametrize("listing", SHOWCASE, ids=lambda row: row["listing_id"])
def test_network_provider_rejects_showcase_before_fetch(listing, monkeypatch):
    from app.services.listings import drom_provider

    def unexpected_network(*args):
        pytest.fail("Synthetic URL reached the network transport")

    monkeypatch.setattr(drom_provider, "get_html", unexpected_network)
    importer = importer_from_env({
        "DROM_LISTINGS_SOURCE": "drom",
        "DROM_LISTINGS_ACCESS_APPROVED": "yes",
        "DROM_LISTINGS_HOSTS": "auto.drom.ru",
        "DROM_LISTINGS_EXTRA_FIXTURE": str(SHOWCASE_PATH),
    })
    with pytest.raises(ListingImportError) as error:
        asyncio.run(importer(listing["listing_url"]))
    assert error.value.code == "listing_unavailable"
