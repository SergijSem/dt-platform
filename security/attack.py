"""Моделювання атак на захищений канал телеметрії scooter-1."""

import json
import sys
import time
from pathlib import Path

import paho.mqtt.client as mqtt
import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "emulator"))

from secure import BROKER, CERTS, PORT, connect, first_seq, load_key, sign

TOPIC = "pzks/scooter-1/telemetry"
TWIN = "http://localhost:8090/api/2/things/org.pzks:scooter-1/features"


def message(seq, speed):
    return {
        "seq": seq,
        "ts": int(time.time() * 1000),
        "v": speed,
        "rpm": 1200.0,
        "i": 12.0,
        "u": 48.0,
        "temp": 35.0,
        "soc": 80.0,
        "brk": False,
        "lck": False,
    }


def show_twin(title):
    time.sleep(1)
    response = requests.get(TWIN, timeout=10)
    response.raise_for_status()
    features = response.json()
    state = json.dumps(features, ensure_ascii=False)
    print(f"{title}: стан двійника: {state[:700]}")
    print("  Значення 15.9 у двійнику:", "15.9" in state)


def send(client, msg, title):
    info = client.publish(TOPIC, json.dumps(msg), qos=1)
    info.wait_for_publish(timeout=5)
    show_twin(title)


# Отримуємо новий блок номерів і ключ справжнього пристрою.
seq = first_seq()
key = load_key("scooter-1")

# 1. Підключення без сертифіката.
anon = mqtt.Client(
    mqtt.CallbackAPIVersion.VERSION2,
    client_id="attack-anonymous"
)
anon.tls_set(ca_certs=str(CERTS / "ca.crt"))

try:
    anon.connect(BROKER, PORT)
    anon.loop_start()
    time.sleep(2)
    print("1. Без сертифіката: підключено =", anon.is_connected())
except Exception as error:
    print("1. Без сертифіката: відмова —", error)
finally:
    if anon.is_connected():
        anon.disconnect()
    anon.loop_stop()

# 2. Інший пристрій намагається писати в топік scooter-1.
other = connect("pump-2")
try:
    send(other, message(seq + 1, 15.9), "2. Чужий сертифікат")
except Exception as error:
    print("2. Чужий сертифікат: публікацію відхилено —", error)
finally:
    other.disconnect()
    other.loop_stop()

# 3. Справжнє повідомлення з правильним HMAC.
device = connect("scooter-1")
genuine = sign(key, TOPIC, message(seq + 2, 6.0))
send(device, genuine, "3. Справжнє повідомлення")

# 4. Підміна швидкості без перерахунку HMAC.
tampered = {**genuine, "seq": seq + 3, "v": 15.9}
send(device, tampered, "4. Підміна швидкості")

# 5. Повторне відтворення справжнього повідомлення.
send(device, genuine, "5. Повторне відтворення")

device.disconnect()
device.loop_stop()
