"""Перевіряльник телеметрії: тег HMAC, вікно номерів, час — умова (1).
Запуск з кореня репозиторію: python security/verifier.py
Читає pzks/<пристрій>/telemetry, прийняті повідомлення ретранслює
в pzks/<пристрій>/verified, відхилені записує в results/rejected.csv.
"""
import csv
import hmac
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "emulator"))
from secure import connect, load_key, tag  # noqa: E402

WINDOW = 64
T_MAX_MS = 5000


class Checker:
    """Стан одного пристрою: найбільший прийнятий номер і множина M."""

    def __init__(self, key):
        self.key = key
        self.n_max = 0
        self.seen = set()

    def check(self, topic, msg, now_ms):
        """Причина відхилення або None, якщо повідомлення прийнято."""
        if not isinstance(msg, dict):
            return "формат"

        mac = str(msg.get("mac", ""))
        if not hmac.compare_digest(mac, tag(self.key, topic, msg)):
            return "тег"

        n = int(msg["seq"])

        if n <= self.n_max - WINDOW:
            return "застарілий номер"

        if n in self.seen:
            return "дублікат"
        
        if n < self.n_max:
            return "перестановка"

        if abs(now_ms - int(msg["ts"])) > T_MAX_MS:
            return "час"

        self.n_max = max(self.n_max, n)
        self.seen = {
            m for m in self.seen | {n}
            if m > self.n_max - WINDOW
        }

        return None


def main():
    Path("results").mkdir(exist_ok=True)

    checkers = {}
    counts = {"прийнято": 0, "відхилено": 0}

    log_file = open(
        "results/rejected.csv",
        "a",
        newline="",
        encoding="utf-8"
    )
    log = csv.writer(log_file)

    def on_message(client, userdata, m):
        name = m.topic.split("/")[1]
        msg = {}

        try:
            if name not in checkers:
                checkers[name] = Checker(load_key(name))

            msg = json.loads(m.payload)
            reason = checkers[name].check(
                m.topic, msg, time.time() * 1000
            )

        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            reason = "формат або невідомий пристрій"

        if reason is None:
            client.publish(
                f"pzks/{name}/verified",
                m.payload,
                qos=1
            )
            counts["прийнято"] += 1
            return

        counts["відхилено"] += 1
        seq = msg.get("seq") if isinstance(msg, dict) else None

        log.writerow([
            int(time.time() * 1000),
            m.topic,
            seq,
            reason
        ])
        log_file.flush()

        print(
            f"ВІДХИЛЕНО {m.topic} seq={seq}: {reason}",
            flush=True
        )

    connect("verifier", "pzks/+/telemetry", on_message)

    print("Перевіряльник працює. Ctrl+C — зупинка", flush=True)

    try:
        while True:
            time.sleep(10)
            print(counts, flush=True)
    except KeyboardInterrupt:
        print(counts)
    finally:
        log_file.close()


if __name__ == "__main__":
    main()


def main():
    Path("results").mkdir(exist_ok=True)

    checkers = {}
    counts = {"прийнято": 0, "відхилено": 0}

    log_file = open(
        "results/rejected.csv",
        "a",
        newline="",
        encoding="utf-8"
    )
    log = csv.writer(log_file)

    def on_message(client, userdata, m):
        name = m.topic.split("/")[1]
        msg = {}

        try:
            if name not in checkers:
                checkers[name] = Checker(load_key(name))

            msg = json.loads(m.payload)
            reason = checkers[name].check(
                m.topic, msg, time.time() * 1000
            )

        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            reason = "формат або невідомий пристрій"

        if reason is None:
            client.publish(
                f"pzks/{name}/verified",
                m.payload,
                qos=1
            )
            counts["прийнято"] += 1
            return

        counts["відхилено"] += 1
        seq = msg.get("seq") if isinstance(msg, dict) else None

        log.writerow([
            int(time.time() * 1000),
            m.topic,
            seq,
            reason
        ])
        log_file.flush()

        print(
            f"ВІДХИЛЕНО {m.topic} seq={seq}: {reason}",
            flush=True
        )

    connect("verifier", "pzks/+/telemetry", on_message)
    print("Перевіряльник працює. Ctrl+C — зупинка", flush=True)

    try:
        while True:
            time.sleep(10)
            print(counts, flush=True)
    except KeyboardInterrupt:
        print(counts)
    finally:
        log_file.close()


if __name__ == "__main__":
    main()
