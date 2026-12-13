"""
Емулятор сенсорів електроскутера: публікує телеметрію через MQTT.

Запуск із кореня репозиторію:
python emulator/emulator.py --rate 1 --count 5

Кожне повідомлення записується також у results/source.csv.
"""

import argparse
import csv
import json
import math
import random
import time
from pathlib import Path

from secure import connect, first_seq, load_key, sign



def sample(t, elapsed, previous_speed):
    """Один відлік усіх сигналів електроскутера у форматі пристрою."""

    # Імітація зміни швидкості під час руху.
    speed = max(0.0, min(50.0,
                         25 + 20 * math.sin(2 * math.pi * t / 60)))
    
    # Гальма активні, якщо швидкість помітно зменшується.
    braking = speed < previous_speed - 0.1

    # Оберти двигуна залежать від швидкості.
    rpm = max(0, min(3000, int(speed * 55 + random.gauss(0, 20))))

    # Струм залежить від навантаження двигуна.
    current = max(0.0, min(50.0,
                           5 + speed * 0.55 + random.gauss(0, 0.5)))

    # Напруга акумулятора.
    voltage = max(36.0, min(54.6,
                            48.0 + random.gauss(0, 0.1)))

    # Температура двигуна.
    temperature = max(-20.0, min(120.0,
                                 35 + current * 0.7
                                 + random.gauss(0, 0.2)))

    # Рівень заряду залежить від часу та навантаження.
    soc = max(0.0, 80.0 - elapsed * current / 20 / 3600 * 100) 

    return {
        "v": round(speed, 2),
        "rpm": rpm,
        "i": round(current, 2),
        "u": round(voltage, 2),
        "temp": round(temperature, 2),
        "soc": round(soc, 2),
        "brk": braking,
        "lck": False
    }


def main():
    ap = argparse.ArgumentParser(
        description="Емулятор сенсорів електроскутера"
    )

    ap.add_argument(
        "--name",
        default="scooter-1",
        help="ім'я двійника"
    )

    ap.add_argument(
        "--rate",
        type=float,
        default=1.0,
        help="кількість повідомлень за секунду"
    )

    ap.add_argument(
        "--count",
        type=int,
        default=0,
        help="кількість повідомлень; 0 — без обмеження"
    )

    args = ap.parse_args()

    if args.rate <= 0:
        ap.error("--rate має бути більше нуля")

    if args.count < 0:
        ap.error("--count не може бути від'ємним")

    topic = f"pzks/{args.name}/telemetry"
    client, key = connect(args.name), load_key(args.name)

    print(
        f"Публікація в {topic}, "
        f"{args.rate} повідомл./с. Ctrl+C — зупинка"
    )

    period = 1 / args.rate
    next_time = time.time()
    start_time = time.time()
    previous_speed = 0.0
    first = seq = first_seq()
    info = None

    output_path = Path("results/source.csv")
    output_path.parent.mkdir(parents=True, exist_ok=True)

    try:
        with open(
            output_path, "w", newline="", encoding="utf-8"
        ) as f:
            log = csv.writer(f, delimiter=";")
            log.writerow([
                "seq", "ts", "v", "rpm", "i",
                "u", "temp", "soc", "brk", "lck"
            ])

            while args.count == 0 or seq - first < args.count:
                seq += 1
                now = time.time()

                msg = {
                    "seq": seq,
                    "ts": int(now * 1000),
                    **sample(now, now - start_time, previous_speed)
                }
                previous_speed = msg["v"]

                signed = sign(key, topic, msg)
                info = client.publish(
                    topic,
                    json.dumps(signed, ensure_ascii=False),
                    qos=1
                )

                log.writerow(msg.values())
                f.flush()

                next_time += period
                time.sleep(max(0.0, next_time - time.time()))

    except KeyboardInterrupt:
        pass

    finally:
        if info is not None:
            info.wait_for_publish(timeout=5)
        client.loop_stop()
        client.disconnect()

    print(f"Надіслано повідомлень: {seq - first}")


if __name__ == "__main__":
    main()
