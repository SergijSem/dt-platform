"""Перевірка відновлення MQTT-з'єднання після 60-секундної відмови брокера."""

import json
import subprocess
import time
from pathlib import Path

import requests

from secure import connect, first_seq, load_key, sign


ROOT = Path(__file__).resolve().parents[1]
COMPOSE = ROOT / "platform" / "docker-compose.yml"

TOPIC = "pzks/scooter-1/telemetry"
THING = "http://localhost:8090/api/2/things/org.pzks:scooter-1"


def compose(*args):
    """Виконання команди Docker Compose."""
    subprocess.run(
        ["docker", "compose", "-f", str(COMPOSE), *args],
        cwd=ROOT,
        check=True,
        timeout=30
    )


def twin():
    response = requests.get(
        THING,
        params={"fields": "features,_revision"},
        auth=("devops", "foobar"),
        timeout=10
    )
    response.raise_for_status()
    return response.json()


def wait_seq(seq, timeout=2):
    """Очікування появи номера повідомлення у цифровому двійнику."""
    deadline = time.monotonic() + timeout

    while time.monotonic() < deadline:
        state = twin()
        sync = state.get("features", {}).get("sync", {}).get("properties", {})

        if sync.get("seq") == seq:
            return state

        time.sleep(0.2)

    return None


def wait_connection(client, connected, timeout):
    """Очікування заданого стану MQTT-з'єднання."""
    deadline = time.monotonic() + timeout

    while time.monotonic() < deadline:
        if client.is_connected() == connected:
            return True
        time.sleep(0.5)

    return False


def test_broker_failure_and_recovery():
    client = connect("scooter-1")
    broker_stopped = False

    try:
        assert wait_connection(client, True, 10), (
            "Початкове MQTT-з'єднання не встановлено"
        )

        print("\nЗупинка Mosquitto на 60 секунд...")
        compose("stop", "-t", "0", "mosquitto")
        broker_stopped = True

        time.sleep(60)

        assert not client.is_connected(), (
            "Клієнт несподівано залишився підключеним під час відмови брокера"
        )

        print("60 секунд минуло. Відновлення Mosquitto...")
        compose("start", "mosquitto")
        broker_stopped = False

        assert wait_connection(client, True, 30), (
            "MQTT-клієнт не перепідключився після відновлення брокера"
        )

        print("MQTT-з'єднання відновлено. Перевірка доставки телеметрії...")

        seq = first_seq() + 1
        key = load_key("scooter-1")
        state = None

        # Повторюємо спробу, щоб дочекатися відновлення підписки перевіряльника.
        for attempt in range(20):
            if attempt > 0:
                seq += 1

            msg = {
                "seq": seq,
                "ts": int(time.time() * 1000),
                "v": 31.5,
                "rpm": 1700,
                "i": 20.0,
                "u": 48.0,
                "temp": 45.0,
                "soc": 80.0,
                "brk": False,
                "lck": False
            }

            signed = sign(key, TOPIC, msg)
            info = client.publish(TOPIC, json.dumps(signed), qos=1)
            info.wait_for_publish(timeout=5)

            assert info.is_published(), "MQTT-повідомлення не опубліковано"

            state = wait_seq(seq, timeout=2)
            if state is not None:
                break

            time.sleep(1)

        assert state is not None, (
            "Після відновлення брокера телеметрія не дійшла до Ditto"
        )

        speed = state["features"]["runningGear"]["properties"]["speed"]
        assert speed == 31.5, f"Неочікувана швидкість у двійнику: {speed}"

        print(f"Успіх: Thing отримав seq={seq}, speed={speed}")
        print("Тест відмови брокера пройдено.")

    finally:
        if broker_stopped:
            print("Аварійне відновлення Mosquitto...")
            compose("start", "mosquitto")

        client.loop_stop()
        client.disconnect()
