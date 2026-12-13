"""Експеримент Г-01: API polling проти SSE."""

import csv
import json
import math
import os
import random
import statistics
import subprocess
import sys
import time

import requests

API = "http://localhost:8090/api/2/things"
THING = "org.pzks:scooter-1"

RUNS = 8
WARMUP = 5
RUN_TIME = 30
POLL_S = 0.25
RATE = 5
SEED = 2026


def observe_poll(stop):
    """A: періодичне опитування API з діагностикою."""
    seen = set()
    samples = []
    url = f"{API}/{THING}/features/sync/properties"

    requests_count = 0
    previous_seq = None

    while time.time() < stop:
        tick = time.time()

        response = requests.get(url, timeout=5)
        response.raise_for_status()

        now = time.time()
        sync = response.json()

        seq = int(sync["seq"])
        requests_count += 1

        if requests_count <= 20:
            print(
                f"API #{requests_count}: "
                f"request={(now - tick) * 1000:.1f} ms, "
                f"seq={seq}, "
                f"delta={seq - previous_seq if previous_seq is not None else '-'}",
                flush=True
            )

        if seq not in seen:
            seen.add(seq)
            samples.append((now, seq, now * 1000 - int(sync["ts"])))

        previous_seq = seq

        time.sleep(max(0, POLL_S - (time.time() - tick)))

    print(
        f"API polling: запитів={requests_count}, "
        f"унікальних станів={len(seen)}",
        flush=True
    )

    return samples

def observe_push(stop):
    """B: отримання push-подій через SSE."""
    samples = []
    seen = set()

    params = {
        "ids": THING,
        "fields": "thingId,features,_revision"
    }
    headers = {"Accept": "text/event-stream"}

    with requests.get(
        API,
        params=params,
        headers=headers,
        stream=True,
        timeout=(5, 45)
    ) as response:
        response.raise_for_status()

        try:
            for line in response.iter_lines(
                chunk_size=1,
                decode_unicode=True
            ):
                now = time.time()

                if now >= stop:
                    break

                if not line or not line.startswith("data:"):
                    continue

                data = line[5:].strip()

                if not data:
                    continue

                try:
                    thing = json.loads(data)
                except json.JSONDecodeError:
                    continue
                sync = (
                    thing.get("features", {})
                    .get("sync", {})
                    .get("properties", {})
                )

                if "seq" not in sync or "ts" not in sync:
                    continue

                seq = int(sync["seq"])

                if seq not in seen:
                    seen.add(seq)
                    age = now * 1000 - int(sync["ts"])
                    samples.append((now, seq, age))

        except requests.exceptions.ReadTimeout:
            pass

    return samples


def percentile(values, q):
    return sorted(values)[max(0, math.ceil(q * len(values)) - 1)]


def main():
    order = ["A"] * RUNS + ["B"] * RUNS
    random.Random(SEED).shuffle(order)

    env = {
        **os.environ,
        "STEPS": "1",
        "STEP_TIME": str(WARMUP + RUN_TIME + 5)
    }

    command = [
        sys.executable, "-m", "locust",
        "-f", "load/locustfile.py",
        "--headless", "--only-summary"
    ]

    with open(
        "results/experiment.csv", "w",
        newline="", encoding="utf-8"
    ) as file:
        out = csv.writer(file)
        out.writerow([
            "run", "variant", "n",
            "shown_pct", "median_ms", "p95_ms"
        ])

        for run, variant in enumerate(order, 1):
            print(
                f"Прогін {run}/16, варіант {variant}...",
                flush=True
            )

            load = subprocess.Popen(
                command,
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL
            )

            start = time.time() + WARMUP
            stop = start + RUN_TIME

            observe = observe_poll if variant == "A" else observe_push

            try:
                samples = [
                    s for s in observe(stop)
                    if s[0] >= start
                ]
                load.wait(timeout=60)

                if load.returncode != 0:
                    raise RuntimeError("Помилка запуску Locust")

                if not samples:
                    raise RuntimeError(
                        f"Прогін {run}: немає отриманих оновлень"
                    )

                ages = sorted(s[2] for s in samples)
                expected = RATE * RUN_TIME

                row = [
                    run,
                    variant,
                    len(ages),
                    round(100 * len(ages) / expected, 1),
                    round(statistics.median(ages), 1),
                    round(percentile(ages, 0.95), 1)
                ]

                out.writerow(row)
                file.flush()
                print(row, flush=True)

            finally:
                if load.poll() is None:
                    load.terminate()
                    load.wait()


if __name__ == "__main__":
    main()
