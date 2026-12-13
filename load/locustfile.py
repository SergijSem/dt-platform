"""Захищене MQTT-навантаження для цифрового двійника електроскутера."""

import csv
import itertools
import json
import os
import sys
import time

from locust import LoadTestShape, User, constant_throughput, task

sys.path.insert(0, "emulator")
from secure import connect, first_seq, load_key, sign

TOPIC = "pzks/scooter-1/telemetry"
RATE = 5
STEPS = [int(n) for n in os.getenv("STEPS", "1,2,5,10,20,40,80").split(",")]
STEP_TIME = int(os.getenv("STEP_TIME", "60"))

SEQ = itertools.count(first_seq() + 1)
KEY = load_key("scooter-1")

os.makedirs("results", exist_ok=True)
LOG_FILE = open("results/sent.csv", "w", newline="", encoding="utf-8")
LOG = csv.writer(LOG_FILE)
LOG.writerow(["seq", "ts", "rate"])


class Gateway(User):
    wait_time = constant_throughput(RATE)

    def on_start(self):
        self.client = connect("scooter-1")

        deadline = time.time() + 5
        while not self.client.is_connected() and time.time() < deadline:
            time.sleep(0.05)

        if not self.client.is_connected():
            raise RuntimeError("Не вдалося підключитися до MQTT через TLS")

    def on_stop(self):
        self.client.loop_stop()
        self.client.disconnect()

    @task
    def publish(self):
        msg = sign(KEY, TOPIC, {
            "seq": next(SEQ),
            "ts": int(time.time() * 1000),
            "v": 25.0,
            "rpm": 1300,
            "i": 15.0,
            "u": 48.0,
            "temp": 45.0,
            "soc": 79.0,
            "brk": False,
            "lck": False
        })

        start = time.perf_counter()
        error = None

        try:
            info = self.client.publish(
                TOPIC, json.dumps(msg), qos=1
            )
            info.wait_for_publish(timeout=5)

            if not info.is_published():
                error = TimeoutError("Немає PUBACK")

        except Exception as exc:
            error = exc

        rate = self.environment.runner.user_count * RATE

        LOG.writerow([msg["seq"], msg["ts"], rate])
        LOG_FILE.flush()

        self.environment.events.request.fire(
            request_type="MQTT",
            name="publish",
            response_length=0,
            response_time=(time.perf_counter() - start) * 1000,
            exception=error
        )


class Steps(LoadTestShape):
    def tick(self):
        step = int(self.get_run_time() // STEP_TIME)

        if step >= len(STEPS):
            LOG_FILE.flush()
            return None

        return STEPS[step], 100
