"""One respondent on the isolated Showcase. Run identical off/on phases."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import ssl
from statistics import median, quantiles
import subprocess
import time
from uuid import uuid4

from load_acceptance import HOST, TLSConnection


def run(args):
    compose = ["docker", "compose", "-p", args.project, "--env-file", str(args.env_file),
               "-f", str(Path(__file__).with_name("compose.yaml")), "-f", str(args.networks)]
    if not args.project.startswith("drom-r4-"):
        raise ValueError("This benchmark requires an isolated R4 Compose project")

    def service(name, *command):
        return subprocess.check_output(compose + ["exec", "-T", name, *command], encoding="utf-8").strip()

    def pg(query):
        return service("postgres", "sh", "-ec",
                       'PGPASSWORD=$(cat /run/secrets/postgres_password); export PGPASSWORD; '
                       'exec psql -XqAt -h 127.0.0.1 -U drom -d drom_profit -w -v ON_ERROR_STOP=1 -c "$1"',
                       "bench", query)

    def counters():
        wal = pg("SELECT pg_wal_lsn_diff(pg_current_wal_insert_lsn(),'0/0')")
        volume = pg("""
             SELECT json_build_object('count',count(*),
                'heap',pg_relation_size('product_analytics_events'),
                'indexes',pg_indexes_size('product_analytics_events'))
             FROM product_analytics_events
        """)
        cpu = [int(service(name, "sh", "-ec", "sed -n 's/^usage_usec //p' /sys/fs/cgroup/cpu.stat"))
               for name in ("backend", "postgres", "nginx", "redis")]
        return int(wal), json.loads(volume), cpu

    def snapshot():
        ids = subprocess.check_output(compose + ["ps", "-q", "--status", "running"], encoding="utf-8").split()
        raw = subprocess.check_output(["docker", "stats", "--no-stream", "--format", "{{json .}}", *ids], encoding="utf-8")
        stats = [{key: row[key] for key in ("Name", "MemUsage", "CPUPerc")} for row in map(json.loads, raw.splitlines())]
        def kb(name, key, filename):
            values = service(name, "cat", filename).splitlines()
            return next(int(line.split()[1]) for line in values if line.startswith(key + ":"))

        return dict(backend_rss_kib=kb("backend", "VmRSS", "/proc/1/status"),
                    postgres_main_rss_kib=kb("postgres", "VmRSS", "/proc/1/status"),
                    docker_vm_available_kib=kb("postgres", "MemAvailable", "/proc/meminfo"), containers=stats)

    wal_before, before, cpu_before = counters()
    started = time.monotonic()
    connection = TLSConnection(HOST, args.port, timeout=15, context=ssl.create_default_context(cafile=args.ca))
    token = None
    samples = []
    imports = []
    batch_calls = 0

    def call(method, path, status, body=None, revision=None):
        headers = {"Host": f"{HOST}:{args.port}", "X-Client-Platform": "web"}
        if token:
            headers["Authorization"] = "Bearer " + token
        if method in {"POST", "PUT"} and path.startswith("/api/cars/"):
            headers["Idempotency-Key"] = str(uuid4())
        if revision is not None:
            headers["X-Car-Revision"] = str(revision)
        if body is not None:
            headers["Content-Type"] = "application/json"
        t0 = time.perf_counter()
        connection.request(method, path, headers=headers, body=json.dumps(body) if body is not None else None)
        response = connection.getresponse()
        payload = response.read()
        elapsed = (time.perf_counter() - t0) * 1000
        if response.status != status:
            raise RuntimeError(f"Synthetic phase unexpected status {response.status} for {method} {path.split('/')[-1]}")
        if path == "/api/cars" and response.getheader("X-Product-Analytics") != args.mode:
            raise RuntimeError("The Showcase flag differs from the benchmark mode")
        if path == "/api/cars/import":
            imports.append(elapsed)
        elif path != "/api/analytics/events":
            samples.append(elapsed)
        return json.loads(payload) if payload else None

    try:
        token = call("POST", "/api/session", 201)["token"]
        assert call("GET", "/api/cars", 200) == []
        car = call("POST", "/api/cars/import", 201, {"url": "https://auto.drom.ru/demo/990000001.html"})
        call("POST", "/api/cars/import", 201, {"url": "https://auto.drom.ru/demo/990000002.html"})
        path = "/api/cars/" + car["id"]
        for index in range(10):
            car = call("PUT", path + "/legal", 200, {
                "status": "found", "categories": ["pledge"], "comment": f"Synthetic check {index}"
            }, revision=car["revision"])
            call("GET", "/api/cars", 200)
            time.sleep(0.27)
        if args.mode == "on":
            now = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
            call("POST", "/api/analytics/events", 204, {"version": 1, "platform": "web", "events": [
                {"id": str(uuid4()), "occurred_at": now, "event": "app_opened"},
                {"id": str(uuid4()), "occurred_at": now, "event": "feature_opened", "feature": "legal"},
            ]})
            batch_calls += 1
    finally:
        connection.close()
    wal_after, after, cpu_after = counters()
    duration = time.monotonic() - started
    expected_events = 17 if args.mode == "on" else 0
    recorded = after["count"] - before["count"]
    return dict(
        mode=args.mode, business_samples=len(samples), duration_s=round(duration, 2),
        p50_ms=round(median(samples), 3),
        p95_ms=round(quantiles(samples, n=20, method="inclusive")[-1], 3),
        import_ms=[round(value, 3) for value in imports],
        wal_bytes=wal_after - wal_before, table=after, analytical_requests=batch_calls, registered=recorded,
        expected_events=expected_events, lost_events=expected_events - recorded,
        cpu_ms={name: (post - pre) / 1000 for name, pre, post in
                zip(("backend", "postgres", "nginx", "redis"), cpu_before, cpu_after)},
        memory=snapshot(),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", default="drom-r4-showcase")
    parser.add_argument("--env-file", required=True, type=Path)
    parser.add_argument("--networks", required=True, type=Path)
    parser.add_argument("--ca", required=True)
    parser.add_argument("--port", type=int, default=29449)
    parser.add_argument("--mode", choices=("on", "off"), required=True)
    print(json.dumps(run(parser.parse_args())))
