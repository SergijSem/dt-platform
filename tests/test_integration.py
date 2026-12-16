"""Інтеграційні тести каналу даних і синхронізації цифрового двійника.

Потребують запущених брокера, перевіряльника, Ditto та історика.
Емулятор і генератор навантаження мають бути зупинені.
"""

import itertools
import json
import math
import time

import requests
from influxdb_client import InfluxDBClient

from secure import connect, first_seq, load_key, sign


TOPIC = "pzks/scooter-1/telemetry"
THING = "http://localhost:8090/api/2/things/org.pzks:scooter-1"

INFLUX = {
    "url": "http://localhost:8086",
    "token": "dt-lab-token",
    "org": "pzks"
}

TARGET_MS = 250
GAMMA = 0.95
N = 300


def test_environment():
    """Перевірка доступності API цифрового двійника."""
    response = requests.get(
        THING,
        params={"fields": "thingId,features,_revision"},
        auth=("devops", "foobar"),
        timeout=10
    )
    response.raise_for_status()
    assert response.json()["thingId"] == "org.pzks:scooter-1"


def signed(seq, speed=25.0):
    """Формування підписаного повідомлення електроскутера."""
    msg = {
        "seq": seq,
        "ts": int(time.time() * 1000),
        "v": speed,
        "rpm": 1500,
        "i": 20.0,
        "u": 48.0,
        "temp": 45.0,
        "soc": 80.0,
        "brk": False,
        "lck": False
    }
    return sign(load_key("scooter-1"), TOPIC, msg)


def twin():
    response = requests.get(
        THING,
        params={"fields": "features,_revision"},
        auth=("devops", "foobar"),
        timeout=10
    )
    response.raise_for_status()
    return response.json()


def publish(client, msg):
    info = client.publish(TOPIC, json.dumps(msg), qos=1)
    info.wait_for_publish(timeout=5)


def wait_seq(seq, timeout=5):
    """Очікування появи номера повідомлення у стані двійника."""
    end = time.time() + timeout

    while time.time() < end:
        state = twin()
        sync = state.get("features", {}).get("sync", {}).get("properties", {})

        if sync.get("seq") == seq:
            return state

        time.sleep(0.1)

    return None


def history():
    """Отримання номерів повідомлень і затримок із InfluxDB."""
    query = '''
    from(bucket: "twin")
      |> range(start: -10m)
      |> filter(fn: (r) => r._measurement == "twin_state")
      |> filter(fn: (r) => r._field == "seq" or r._field == "sync_ms")
      |> pivot(rowKey: ["_time"], columnKey: ["_field"], valueColumn: "_value")
    '''

    with InfluxDBClient(**INFLUX) as client:
        tables = client.query_api().query(query)

    return {
        int(record["seq"]): float(record["sync_ms"])
        for table in tables
        for record in table.records
        if "seq" in record.values and "sync_ms" in record.values
    }


def wait_history(sequences, timeout=20):
    """Очікування запису всіх заданих повідомлень істориком."""
    end = time.time() + timeout

    while time.time() < end:
        delays = history()

        if all(seq in delays for seq in sequences):
            return delays

        time.sleep(0.5)

    return history()


def test_genuine_message_reaches_twin_and_history():
    client = connect("scooter-1")

    try:
        seq = first_seq() + 1
        publish(client, signed(seq, speed=27.5))

        state = wait_seq(seq)
        assert state is not None, "Двійник не отримав повідомлення"

        features = state["features"]
        assert features["runningGear"]["properties"]["speed"] == 27.5
        assert features["motor"]["properties"]["rpm"] == 1500
        assert features["battery"]["properties"]["stateOfCharge"] == 80.0

        delays = wait_history([seq])
        assert seq in delays, "Історик не записав повідомлення"

    finally:
        client.loop_stop()
        client.disconnect()


def test_forged_message_does_not_change_twin():
    client = connect("scooter-1")

    try:
        before = twin()
        seq = first_seq() + 1

        forged = signed(seq)
        forged["v"] = 55.0  # змінено дані без перерахунку HMAC

        publish(client, forged)
        time.sleep(2)

        after = twin()
        assert after["_revision"] == before["_revision"]
        assert after["features"] == before["features"]

    finally:
        client.loop_stop()
        client.disconnect()


def test_out_of_order_message_does_not_change_twin():
    client = connect("scooter-1")

    try:
        start_seq = first_seq() + 1
        older_seq = start_seq
        newer_seq = start_seq + 1

        # Спочатку надсилаємо новіше повідомлення.
        publish(client, signed(newer_seq, speed=35.0))

        state = wait_seq(newer_seq)
        assert state is not None, "Нове повідомлення не застосовано"

        # Зберігаємо стан двійника після нового повідомлення.
        revision = state["_revision"]
        features = state["features"]

        # Тепер надсилаємо старіше, але коректно підписане повідомлення.
        publish(client, signed(older_seq, speed=15.0))
        time.sleep(2)

        after = twin()

        # Старе повідомлення не повинно змінити двійник.
        assert after["_revision"] == revision
        assert after["features"] == features

    finally:
        client.loop_stop()
        client.disconnect()


def test_sync_latency_nfr01():
    client = connect("scooter-1")

    try:
        start_seq = first_seq() + 1
        sequences = list(range(start_seq, start_seq + N))

        start = time.monotonic()

        for index, seq in enumerate(sequences):
            publish(client, signed(seq))

            # Планування відправлення з частотою 20 повідомлень/с.
            target = start + (index + 1) * 0.05
            time.sleep(max(0, target - time.monotonic()))

        delays = wait_history(sequences)

        lost = [seq for seq in sequences if seq not in delays]
        over = sum(
            1 for seq in sequences
            if seq in delays and delays[seq] > TARGET_MS
        )

        k_max = math.floor((1 - GAMMA) * N)

        print(
            f"n={N}, втрачено={len(lost)}, "
            f"понад {TARGET_MS} мс: {over}, допустимо: {k_max}"
        )

        assert not lost, f"Втрачено повідомлення: {len(lost)}"
        assert over <= k_max

    finally:
        client.loop_stop()
        client.disconnect()
