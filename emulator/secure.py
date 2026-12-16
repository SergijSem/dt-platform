"""Захищений канал пристрою: взаємний TLS, тег HMAC-SHA-256, номери.
Спільний модуль емулятора, перевіряльника, тестів і навантаження.
"""
import base64
import hashlib
import hmac
import json
from pathlib import Path
import paho.mqtt.client as mqtt

ROOT = Path(__file__).resolve().parent.parent
CERTS = ROOT / "platform" / "certs"
BROKER, PORT = "localhost", 8883

def connect(name, subscribe=None, on_message=None):
    """Підключення до брокера з сертифікатом platform/certs/<name>.crt."""
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    client.tls_set(ca_certs=str(CERTS / "ca.crt"),
                   certfile=str(CERTS / f"{name}.crt"),
                   keyfile=str(CERTS / f"{name}.key"))

    # Автоматичне перепідключення після втрати зв'язку з брокером.
    client.reconnect_delay_set(min_delay=1, max_delay=5)

    if subscribe: # підписка після кожного (пере)підключення
        client.on_connect = lambda c, *rest: c.subscribe(subscribe, qos=1)
    client.on_message = on_message
    client.connect(BROKER, PORT)
    client.loop_start()

    return client

def load_key(name):
    """Ключ HMAC пристрою з security/keys/<name>.key (64 шістнадцяткові)."""
    path = ROOT / "security" / "keys" / f"{name}.key"
    return bytes.fromhex(path.read_text().strip())

def tag(key, topic, msg):
    """Тег над топіком (у ньому ім’я пристрою), seq, ts і даними."""
    body = {k: v for k, v in msg.items() if k != "mac"}
    data = topic + "\n" + json.dumps(body, sort_keys=True,
                                       separators=(",", ":"))
    digest = hmac.new(key, data.encode(), hashlib.sha256).digest()
    return base64.b64encode(digest).decode()

def sign(key, topic, msg):
    """Повідомлення з полем mac — тегом HMAC-SHA-256 у Base64."""
    return {**msg, "mac": tag(key, topic, msg)}

def first_seq():
    """Номери не повторюються між запусками: запуск бере новий блок."""
    path = ROOT / "emulator" / "seq.txt"
    n = int(path.read_text()) if path.exists() else 0
    path.write_text(str(n + 1_000_000))
    return n
