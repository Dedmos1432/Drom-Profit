"""HTTP-only negative probes. Run after mobile acceptance; uses no real Drom transport."""
from concurrent.futures import ThreadPoolExecutor
import time
from uuid import uuid4

from tls_client import new_session, request


def main():
    token = new_session()

    def import_url(url):
        return request("POST", "/api/cars/import", {"url": url}, token=token, key=str(uuid4()))

    def retry_after(headers):
        return int({key.lower(): value for key, value in headers.items()}["retry-after"])

    def expect(url, status, code, *, retry=None):
        actual, headers, body = import_url(url)
        assert (actual, body.get("code")) == (status, code), (actual, body)
        assert body.get("message")
        if retry is not None:
            assert retry_after(headers) >= retry
        print(f"R2_HTTP {actual} {code}; safe message retained" + ("; Retry-After retained" if retry else ""))

    expect("not a URL", 400, "invalid_url")
    expect("https://example.org/123456.html", 400, "unsupported_source")
    expect("https://auto.drom.ru/demo/990000099.html", 404, "listing_unavailable")
    assert import_url("https://auto.drom.ru/demo/990000001.html")[0] == 201
    expect("https://auto.drom.ru/demo/990000001.html", 409, "duplicate_listing")
    expect("https://auto.drom.ru/example-city/example/hybrid/990100403.html", 403, "source_forbidden")
    time.sleep(6)
    expect("https://auto.drom.ru/example-city/example/hybrid/990100503.html", 503, "source_unavailable")
    time.sleep(6)
    expect("https://auto.drom.ru/example-city/example/hybrid/990100429.html", 429, "source_rate_limited", retry=1)
    # Exercise the unchanged Nginx limiter using synthetic malformed input only.
    # No loop retries a source request and no gate/authority is reset.
    with ThreadPoolExecutor(max_workers=12) as executor:
        responses = list(executor.map(lambda _: import_url("not a URL"), range(24)))
    edge = [item for item in responses if item[0] == 429 and item[2].get("code") == "edge_rate_limited"]
    assert edge and all(retry_after(item[1]) > 0 for item in edge)
    print("R2_HTTP 429 edge_rate_limited; safe message and Retry-After retained")
    print("HTTP probes passed; these do not substitute for the instrumented mobile acceptance")


if __name__ == "__main__":
    main()
