#!/usr/bin/env python3
"""Replay approved synthetic D6 traffic through the private HTTPS loopback."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
import http.client
import json
import math
import os
from pathlib import Path
import random
import socket
import ssl
import threading
import time
from uuid import uuid4


HOST = "drom-profit.ru"
IMPORT = "https://auto.drom.ru/demo/990000001.html"


class TLSConnection(http.client.HTTPSConnection):
    def connect(self):
        raw = socket.create_connection(("127.0.0.1", self.port), self.timeout)
        try:
            self.sock = self._context.wrap_socket(raw, server_hostname=HOST)
        except Exception:
            raw.close()
            raise


@dataclass
class Call:
    at: float
    group: str
    seconds: float
    status: int
    outcome: str
    size: int = 0


class Traffic:
    def __init__(self, port, ca, record):
        self.http = TLSConnection(HOST, port, timeout=46, context=ssl.create_default_context(cafile=str(ca)))
        self.events = record

    def close(self):
        self.http.close()

    def request(self, method, path, group, expected, *, token=None, key=None, revision=None, body=None,
                confirmation=None):
        headers = {"Host": HOST}
        if token:
            headers["Authorization"] = "Bearer " + token
        if key:
            headers["Idempotency-Key"] = key
        if revision is not None:
            headers["X-Car-Revision"] = str(revision)
        if confirmation:
            headers["X-Confirmation-Token"] = confirmation
        payload = None
        if body is not None:
            payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        t0 = time.perf_counter()
        stamp = time.time()
        status, outcome, content, retry = 0, "transport_error", None, None
        raw = b""
        try:
            self.http.request(method, path, body=payload, headers=headers)
            response = self.http.getresponse()
            status = response.status
            retry = response.getheader("Retry-After")
            raw = response.read()
            content = json.loads(raw) if raw else None
            code = content.get("code") if isinstance(content, dict) else None
            if status in expected and (status != 409 or code == "confirmation_required"):
                outcome = "ok"
            elif status == 429:
                outcome = {
                    "edge_rate_limited": "edge_429",
                    "source_rate_limited": "source_429",
                }.get(code, "unexpected_status")
            elif status >= 500:
                outcome = "unexpected_5xx"
            else:
                outcome = "unexpected_status"
        except (OSError, ValueError, http.client.HTTPException):
            self.http.close()
        self.events.append(Call(stamp, group, time.perf_counter()-t0, status, outcome, len(raw)))
        return outcome, content, retry


def percentiles(values):
    points = sorted(round(x * 1000, 3) for x in values)
    if not points:
        return {"count": 0}
    return {f"p{q}": points[math.ceil(q * len(points) / 100) - 1] for q in (50, 95, 99)} | {
        "count": len(points), "max": points[-1]}


def summarize(events, clients, started, duration, cycles=0):
    groups = defaultdict(list)
    for entry in events:
        groups[entry.group].append(entry)
    return {
        "started": started, "duration_seconds": round(duration, 3), "clients": clients, "cycles": cycles,
        "requests": len(events),
        "requests_per_second": round(len(events) / duration, 3) if duration else 0,
        "outcomes": dict(Counter(x.outcome for x in events)),
        "statuses": dict(Counter(str(x.status) for x in events)),
        "latency_ms": {name: percentiles(x.seconds for x in series if x.outcome == "ok") for name, series in groups.items()},
        "edge_latency_ms": percentiles(x.seconds for x in events if x.outcome == "edge_429"),
    }


def setup_sessions(args, limit):
    events = []
    time_started = time.time()
    tokens = []
    gate = threading.Barrier(limit)

    def first():
        client = Traffic(args.port, args.ca, events)
        try:
            gate.wait(timeout=20)
            outcome, response, _ = client.request("POST", "/api/session", "session", (201,))
            return response["token"] if outcome == "ok" else None
        finally:
            client.close()

    with ThreadPoolExecutor(max_workers=limit) as pool:
        tokens.extend(token for token in pool.map(lambda _: first(), range(limit)) if token)
    client = Traffic(args.port, args.ca, events)
    try:
        # Keep the NAT unchanged. Nominal quota is one new session per ten seconds.
        deadline = time.monotonic() + 11 * limit
        while len(tokens) < limit and time.monotonic() < deadline:
            time.sleep(10.3)
            outcome, response, _ = client.request("POST", "/api/session", "session", (201,))
            if outcome == "ok":
                tokens.append(response["token"])
    finally:
        client.close()
    if len(tokens) != limit:
        raise RuntimeError("Unable to seed all independent synthetic sessions")
    args.dataset.write_text(json.dumps(tokens), encoding="utf-8")
    return summarize(events, limit, time_started, time.time() - time_started), events


def retry_after(value, fallback):
    return min(12, max(.25, float(value))) if value and value.isdigit() else fallback


class Actor:
    def __init__(self, agent, token, seed):
        self.agent = agent
        self.token = token
        self.rng = random.Random(seed)
        self.car = None
        self.id = None
        self.cycles = 0

    def call(self, method, path, label, expected=(200,), **kwargs):
        for attempt in range(3):
            outcome, value, wait = self.agent.request(method, path, label, expected,
                                                      token=self.token, **kwargs)
            if outcome == "ok":
                return value
            if outcome != "edge_429" or attempt == 2:
                return None
            time.sleep(retry_after(wait, .45 + self.rng.random() * .35))
        return None

    def update(self, method, suffix, group, body=None, expected=(200,)):
        result = self.call(method, f"/api/cars/{self.id}{suffix}", group, expected,
                           key=str(uuid4()), revision=self.car["revision"], body=body)
        if isinstance(result, dict) and "revision" in result:
            self.car = result
        return result

    def initialize(self):
        cars = self.call("GET", "/api/cars", "list")
        if not cars:
            return False
        self.car = cars[0]
        self.id = self.car["id"]
        return True

    def import_one(self, url):
        imported = self.call("POST", "/api/cars/import", "import", (201,), body={"url": url}, key=str(uuid4()))
        return bool(imported)

    def cycle(self, deadline, think=(1.5, 2.7)):
        if time.monotonic() >= deadline:
            return False
        path = f"/api/cars/{self.id}"
        pending = []
        last_created = {}

        def read_list():
            return self.call("GET", "/api/cars", "list")

        def read_card():
            current = self.call("GET", path, "detail")
            if current is not None:
                self.car = current
            return current

        def add(group, suffix, data):
            old_ids = {row["id"] for row in self.car[group]}
            result = self.update("POST", f"/{suffix}", f"create_{suffix}", data, (201,))
            if result is not None:
                created = next((row["id"] for row in result[group] if row["id"] not in old_ids), None)
                if created:
                    pending.append((suffix,created))
                    last_created[suffix] = created
            return result

        def update_expense():
            ident = last_created.get("expenses")
            return self.update("PUT", f"/expenses/{ident}", "update_expense",
                               {"title":"D6 synthetic expense","amount":321}) if ident else True

        steps = (
            read_list, read_card,
            lambda: add("expenses","expenses",{"title":"D6 synthetic expense","amount":None}),
            update_expense,
            lambda: add("benefits","benefits",{"title":"D6 synthetic benefit","amount":200}),
            lambda: add("defects","defects",{"title":"D6 synthetic defect","severity":"minor"}),
            lambda: add("notes","notes",{"title":"D6 🧪","text":"Синтетическая заметка · 日本語 🚙"}),
            lambda: self.update("PUT","/negotiation","negotiation",
                                {"negotiated_price":self.car["listing"]["price"]-self.rng.randrange(1,1000)}),
            read_card,
        )
        successful = True
        for action in steps:
            if time.monotonic() >= deadline:
                successful = False
                break
            successful = bool(action()) and successful
            pause = min(self.rng.uniform(*think), max(0, deadline - time.monotonic()))
            time.sleep(pause)
        for suffix, ident in reversed(pending):
            result = self.update("DELETE",f"/{suffix}/{ident}",f"delete_{suffix}",expected=(200,409))
            if isinstance(result,dict) and result.get("code") == "confirmation_required":
                confirmation = result["confirmation"]["confirmation_token"]
                # The conflict did not return a new car revision.
                self.car = self.call("GET",path,"detail") or self.car
                result = self.call("DELETE",f"{path}/{suffix}/{ident}",f"delete_{suffix}",key=str(uuid4()),
                                   revision=self.car["revision"],confirmation=confirmation)
                if result and "revision" in result:
                    self.car = result
            successful = bool(result and "revision" in result) and successful
            time.sleep(min(.45,max(0,deadline-time.monotonic())))
        if successful:
            self.cycles += 1
        return successful


def exercise(args, tokens, clients, seconds, *, burst=False, label=None, initial_imports=False):
    events = []
    wall = time.time()
    until = time.monotonic() + seconds
    gate = threading.Barrier(clients)
    imported = Counter()
    unavailable = set()
    disposition = threading.Lock()

    def handle(pair):
        number, token = pair
        client = Traffic(args.port, args.ca, events)
        actor = Actor(client, token, number + clients * 19)
        try:
            gate.wait(timeout=20)
            if burst:
                for _ in range(6):
                    client.request("GET","/api/cars","list",(200,),token=token)
                return 0
            if not actor.initialize():
                with disposition:
                    unavailable.add(number)
                return 0
            if initial_imports:
                time.sleep(min(5.2 * number, max(0,until-time.monotonic())))
                if time.monotonic() < until:
                    # Later clients can outwait Nginx's keepalive during this scheduled pause.
                    client.close()
                    success = actor.import_one(IMPORT)
                    with disposition:
                        imported["succeeded" if success else "failed"] += 1
            while time.monotonic() < until:
                actor.cycle(until)
            return actor.cycles
        finally:
            client.close()
    with ThreadPoolExecutor(max_workers=clients) as pool:
        cycles = sum(pool.map(handle,enumerate(tokens[:clients])))
    return summarize(events,clients,wall,time.time()-wall,cycles) | {
        "label": label or str(clients),
        "import_session_results": dict(imported),
        "uninitialized_clients": len(unavailable),
    }, events


def nat_six(args, token):
    client = Traffic(args.port,args.ca,[])
    outcomes=[]
    started=time.time()
    try:
        for index in range(1,7):
            outcome, _, _ = client.request("POST","/api/cars/import","import",(201,),token=token,
                  key=str(uuid4()),body={"url":f"https://auto.drom.ru/demo/{990000000+index}.html"})
            outcomes.append(outcome)
    finally:
        client.close()
    return summarize(client.events,1,started,time.time()-started) | {"six_sequential":outcomes},client.events


def large_series(args, tokens):
    events=[]
    wall=time.time()
    for token in tokens:
        client=Traffic(args.port,args.ca,events)
        try:
            for _ in range(10):
                outcome,cars,_=client.request("GET","/api/cars","large_list",(200,),token=token)
                if outcome=="ok" and cars:
                    client.request("GET",f"/api/cars/{cars[0]['id']}","large_detail",(200,),token=token)
                time.sleep(.25)
        finally:
            client.close()
    stats=summarize(events,len(tokens),wall,time.time()-wall)
    stats["largest_response_bytes"]=max((entry.size for entry in events),default=0)
    return stats,events


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port",type=int,required=True)
    parser.add_argument("--ca",type=Path,required=True)
    parser.add_argument("--dataset",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--mode",choices=("sessions","profiles","long","large","nat"),required=True)
    parser.add_argument("--seconds",type=int,default=80)
    parser.add_argument("--clients",type=int,default=5)
    parser.add_argument("--profile",default="idle,1,5,10,20,burst")
    parser.add_argument("--initial-imports",action="store_true")
    args=parser.parse_args()
    if not 1024 <= args.port <= 65535 or not 1 <= args.clients <= 24 or args.seconds < 1:
        parser.error("bounded loopback port, clients and duration are required")
    os.umask(0o077)
    results, rows=[],[]

    def capture(stats,events):
        results.append(stats)
        rows.extend(events)
        args.output.write_text(json.dumps(results,indent=2),encoding="utf-8")
        with args.output.with_suffix(".jsonl").open("w",encoding="utf-8") as file:
            for item in rows:
                file.write(json.dumps(asdict(item))+"\n")
        print(json.dumps(stats),flush=True)

    if args.mode=="sessions":
        capture(*setup_sessions(args,args.clients))
    else:
        tokens=json.loads(args.dataset.read_text(encoding="utf-8"))
        if not isinstance(tokens,list) or not tokens or any(not isinstance(value,str) or not value for value in tokens):
            parser.error("expected a private synthetic session list")
        if args.mode=="long":
            if len(tokens)<args.clients:
                parser.error("insufficient independent synthetic sessions")
            capture(*exercise(args,tokens,args.clients,args.seconds,label="long",initial_imports=args.initial_imports))
        elif args.mode=="profiles":
            for label in args.profile.split(","):
                if label=="idle":
                    wall=time.time()
                    time.sleep(args.seconds)
                    capture(summarize([],0,wall,time.time()-wall)|{"label":"idle"},[])
                    continue
                clients=20 if label=="burst" else int(label)
                if not 1<=clients<=20 or len(tokens)<clients:
                    parser.error("insufficient independent synthetic sessions")
                capture(*exercise(args,tokens,clients,args.seconds,burst=(label=="burst"),label=label))
                time.sleep(4)
        elif args.mode=="nat":
            capture(*nat_six(args,tokens[0]))
        else:
            capture(*large_series(args,tokens))


if __name__=="__main__":
    main()
