"""Replay local HTML with in-memory snapshots and print only aggregate counts."""

import argparse
import json
from collections import Counter
from pathlib import Path

from app.services.listings.encoding import decode_html
from app.services.listings.html_parser import _Collector
from app.services.listings.live_parser import LiveParser
from app.services.listings.safe_http import HttpResponse
from app.services.listings.urls import HostAllowlist


def replay(directory, hosts, photo_hosts, inspect_description):
    outcomes, fields, descriptions = Counter(), Counter(), Counter()
    identities = []
    for path in sorted(directory.rglob("*.html")):
        body = path.read_bytes()
        meta = _Collector()
        meta.feed(decode_html(body))
        candidates = set(meta.page_urls)
        if len(candidates) != 1:
            outcomes["missing_or_conflicting_page_url"] += 1
            continue
        parser = LiveParser(
            hosts, lambda url: HttpResponse(url, 200, {}, body),
            photo_hosts=photo_hosts, description_allowed=inspect_description,
        )
        target = parser.canonicalize(candidates.pop())
        if target.get("kind") == "failure":
            outcomes[target["code"]] += 1
            continue
        identities.append((target["listing_id"], target["canonical_url"]))
        result = parser.fetch_normalized(target)
        if result["kind"] == "failure":
            outcomes[result["code"]] += 1
            continue
        outcomes["snapshot"] += 1
        snapshot = result["listing"]
        descriptions[snapshot["description_status"]] += 1
        for key, value in (snapshot | snapshot["characteristics"]).items():
            if key != "characteristics" and value is not None and value != []:
                fields[key] += 1
        fields["gallery_urls"] += len(snapshot["image_urls"])
    return {"outcomes": outcomes, "fields": fields, "description_statuses": descriptions}, identities


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path)
    cli.add_argument("--host", action="append", required=True)
    cli.add_argument("--photo-host", action="append")
    cli.add_argument("--inspect-description", action="store_true")
    cli.add_argument("--mapping", type=Path, help="Local output for canonical URLs and listing IDs only")
    args = cli.parse_args()
    hosts = HostAllowlist(args.host)
    photos = HostAllowlist(args.photo_host) if args.photo_host else None
    summary, identities = replay(args.directory, hosts, photos, args.inspect_description)
    print(json.dumps(summary, indent=2, sort_keys=True))
    if args.mapping:
        with args.mapping.open("x", encoding="utf-8", newline="\n") as output:
            output.write("listing_id\tcanonical_url\n")
            for listing_id, url in identities:
                output.write(f"{listing_id}\t{url}\n")


if __name__ == "__main__":
    main()
