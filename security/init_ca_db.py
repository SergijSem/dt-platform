"""Формує базу OpenSSL CA на основі вже виданих сертифікатів."""

import subprocess
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CERT_DIR = ROOT / "platform" / "certs"
DB_DIR = ROOT / "security" / "ca-db"

CERTIFICATES = [
    "server",
    "pump-1",
    "pump-2",
    "scooter-1",
    "verifier",
    "ditto",
]


def get_certificate_info(name):
    """Отримує серійний номер, термін дії та власника сертифіката."""
    cert = CERT_DIR / f"{name}.crt"

    result = subprocess.run(
        [
            "openssl", "x509", "-in", str(cert), "-noout",
            "-serial", "-enddate", "-subject", "-nameopt", "compat",
        ],
        capture_output=True,
        text=True,
        check=True,
    )

    values = dict(
        line.split("=", 1)
        for line in result.stdout.splitlines()
    )

    expiry = datetime.strptime(
        values["notAfter"], "%b %d %H:%M:%S %Y %Z"
    ).strftime("%y%m%d%H%M%SZ")

    return (
        expiry,
        values["serial"].removeprefix("serial=").upper(),
        values["subject"],
    )


def main():
    DB_DIR.mkdir(parents=True, exist_ok=True)
    (DB_DIR / "newcerts").mkdir(exist_ok=True)

    records = []

    for name in CERTIFICATES:
        expiry, serial, subject = get_certificate_info(name)
        records.append(
            f"V\t{expiry}\t\t{serial}\tunknown\t{subject}"
        )

    index = DB_DIR / "index.txt"
    index.write_text("\n".join(records) + "\n", encoding="utf-8")

    serial = CERT_DIR / "scooter-1.crt"
    serial_result = subprocess.run(
        ["openssl", "x509", "-in", str(serial), "-noout", "-serial"],
        capture_output=True,
        text=True,
        check=True,
    )
    last_serial = serial_result.stdout.strip().split("=", 1)[1]
    next_serial = f"{int(last_serial, 16) + 1:X}"

    (DB_DIR / "serial").write_text(next_serial + "\n", encoding="ascii")

    crlnumber = DB_DIR / "crlnumber"
    if not crlnumber.exists():
        crlnumber.write_text("1000\n", encoding="ascii")

    print("Базу обліку сертифікатів сформовано.")
    print(f"Зареєстровано сертифікатів: {len(records)}")
    print(f"Файл реєстру: {index}")
    print(index.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
