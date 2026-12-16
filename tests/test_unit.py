"""Модульні тести: HMAC, захист від повторів і мапінг телеметрії."""

import json
import subprocess
from pathlib import Path

import pytest

from secure import sign
from verifier import T_MAX_MS, WINDOW, Checker
from emulator import sample

KEY = b"k" * 32
TOPIC = "pzks/scooter-1/telemetry"
NOW = 1_800_000_000_000


def msg(seq, ts=NOW, v=25.0):
    return sign(KEY, TOPIC, {
        "seq": seq,
        "ts": ts,
        "v": v,
        "rpm": 1500,
        "i": 20.0,
        "u": 48.0,
        "temp": 45.0,
        "soc": 80.0,
        "brk": False,
        "lck": False,
    })


def test_genuine_message_accepted():
    assert Checker(KEY).check(TOPIC, msg(1), NOW) is None


@pytest.mark.parametrize("change", [
    {"v": 15.9},
    {"seq": 2},
    {"ts": NOW + 1},
    {"mac": ""},
])
def test_changed_field_rejected(change):
    assert Checker(KEY).check(TOPIC, {**msg(1), **change}, NOW) == "тег"


def test_other_topic_rejected():
    assert Checker(KEY).check(
        "pzks/scooter-2/telemetry", msg(1), NOW
    ) == "тег"


def test_window_and_duplicates():
    checker = Checker(KEY)

    assert checker.check(TOPIC, msg(100), NOW) is None
    assert checker.check(TOPIC, msg(100), NOW) == "дублікат"
    assert checker.check(TOPIC, msg(99), NOW) == "перестановка"
    assert checker.check(TOPIC, msg(101), NOW) is None
    assert checker.check(TOPIC, msg(100 - WINDOW), NOW) == "застарілий номер"


def test_stale_time_rejected():
    old = msg(5, ts=NOW - T_MAX_MS - 1)
    assert Checker(KEY).check(TOPIC, old, NOW) == "час"


def test_mapping_to_scooter_twin():
    root = Path(__file__).resolve().parent.parent
    script = (root / "platform" / "mapping.js").read_text(encoding="utf-8")

    device = {
        "seq": 7,
        "ts": 1,
        "v": 25.5,
        "rpm": 1500,
        "i": 20.0,
        "u": 48.0,
        "temp": 62.0,
        "soc": 80.0,
        "brk": False,
        "lck": True,
    }

    script += f"""
var Ditto = {{ buildDittoProtocolMsg: function () {{
    return Array.prototype.slice.call(arguments);
}} }};
console.log(JSON.stringify(mapToDittoProtocolMsg(
    {{ "mqtt.topic": "pzks/scooter-1/verified" }},
    '{json.dumps(device)}'
)));
"""

    result = json.loads(subprocess.run(
        ["node", "-e", script],
        check=True,
        capture_output=True,
        text=True,
    ).stdout)

    features = result[8]

    assert result[1] == "scooter-1"
    assert result[6] == "/features"
    assert features["runningGear"]["properties"]["speed"] == 25.5
    assert features["motor"]["properties"] == {
        "rpm": 1500,
        "temperature": 62.0,
    }
    assert features["battery"]["properties"] == {
        "current": 20.0,
        "voltage": 48.0,
        "stateOfCharge": 80.0,
    }
    assert features["brakes"]["properties"]["active"] is False
    assert features["security"]["properties"]["locked"] is True
    assert features["sync"]["properties"] == {"seq": 7, "ts": 1}


def test_emulator_sample_matches_signal_ranges():
    data = sample(10.0, 10.0, 20.0)

    assert 0 <= data["v"] <= 60
    assert 0 <= data["rpm"] <= 3000
    assert 0 <= data["i"] <= 50
    assert 36 <= data["u"] <= 54.6
    assert -20 <= data["temp"] <= 120
    assert 0 <= data["soc"] <= 100
    assert isinstance(data["brk"], bool)
    assert isinstance(data["lck"], bool)