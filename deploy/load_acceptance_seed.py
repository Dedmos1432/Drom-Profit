#!/usr/bin/env python3
"""Populate the documented D6 fixtures through the production Store in a new lab."""

import json
import os
import random
import sys
from uuid import uuid4

from app import store
from app.db import make_engine, session_for
from app.services.demo_adapter import DemoParser, ImportAdapter


DEMO_BASE = "https://auto.drom.ru/demo/"


def populate(db, tokens):
    sessions = [store.authenticate(db, token) for token in tokens]
    if len(set(sessions)) != 23 or any(store.list_cars(db, session) for session in sessions):
        raise SystemExit("D6 seeding requires 23 distinct, empty synthetic sessions")

    parser = DemoParser()
    first = next(iter(parser.index.values()))
    urls = []
    for index in range(1, 21):
        listing_id = str(992010000 + index)
        url = f"{DEMO_BASE}{listing_id}.html"
        parser.index[listing_id, url] = dict(first, listing_id=listing_id, listing_url=url)
        urls.append(url)

    adapter = ImportAdapter(parser, "demo")
    randomizer = random.Random(44)
    sizes = [5] * 5 + [6] * 15 + [12, 20]
    for position, (session, size) in enumerate(zip(sessions, sizes)):
        for index, url in enumerate(urls[:size]):
            _, car = store.import_car(db, session, str(uuid4()), url, adapter.canonicalize, adapter.snapshot)
            if position < 20 or index:
                continue
            groups = {
                "createExpense": [
                    {"title": f"D6 expense {n}", "amount": 300 + n} for n in range(50)
                ],
                "createBenefit": [
                    {"title": f"D6 benefit {n}", "amount": 100 + n} for n in range(50)
                ],
                "createNote": [
                    {
                        "title": f"D6 note {n}",
                        "text": "".join(randomizer.choices("abcdeжщ😊λ🚙", k=20000 if n == 0 else 10000)),
                    }
                    for n in range(20)
                ],
            }
            for operation, items in groups.items():
                for body in items:
                    _, car = store.mutate(
                        db, session, str(uuid4()), "POST", operation, {"car_id": car["id"]}, body, car["revision"]
                    )

    return {"ordinary_sessions": 20, "large_sizes": [12, 20], "initial_five_car_sessions": 5, "empty_nat_session": 1}


def main():
    if os.environ.get("DROM_D6_SYNTHETIC_LAB") != "1" or os.environ.get("DROM_LISTINGS_SOURCE") != "demo":
        raise SystemExit("D6 seeding requires explicit opt-in in a synthetic demo lab")
    tokens = json.load(sys.stdin)
    if not isinstance(tokens, list) or len(tokens) != 23 or any(not isinstance(token, str) or not token for token in tokens):
        raise SystemExit("Provide the generator's 23 private D6 synthetic Bearers on stdin")
    engine = make_engine()
    try:
        with session_for(engine) as db:
            print(json.dumps(populate(db, tokens)))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
