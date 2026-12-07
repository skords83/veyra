"""Run the hardware simulator through the HTTP API of a disposable test stack."""
import json
import os
import subprocess
import sys
from pathlib import Path
from urllib.request import Request
from http_admin import urlopen

BASE_URL = os.getenv("VEYRA_BROWSER_URL", "http://127.0.0.1:8787")


def browser_request(path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    with urlopen(Request(BASE_URL + path, data=data, headers={"Content-Type": "application/json"}),
                 timeout=10) as response:
        return json.load(response)


def simulate(*args, choice="", success=True):
    env = dict(os.environ)
    if os.getenv('VEYRA_TEST_CA'):
        env['SSL_CERT_FILE'] = os.environ['VEYRA_TEST_CA']
    result = subprocess.run(
        [sys.executable, "-m", "app.device_simulator", "--url", BASE_URL, *args],
        cwd=Path(__file__).resolve().parents[1], input=choice, text=True, capture_output=True, timeout=30, env=env,
    )
    assert result.returncode == (0 if success else 1), result
    return result.stdout + result.stderr


def main():
    if not os.getenv("VEYRA_DEVICE_KEY"):
        raise SystemExit("VEYRA_DEVICE_KEY für den isolierten Testserver setzen")
    product, *_ = browser_request("/products?q=Jade+White")
    spool = browser_request("/spools", {
        "product_id": product["id"], "initial_weight_g": 1000, "remaining_weight_g": 900, "tare_weight_g": 200,
    })["id"]
    path = f"/spools/{spool}"
    assert "HTTP 404" in simulate("lookup", "D0FF", success=False)
    assert spool in simulate("assign", spool, "D0FF")
    assert spool in simulate("lookup", "d0:ff")
    pending = simulate("weigh", "D0FF", "850", choice="\n")
    assert "850 g brutto − 200 g Leergewicht = 650 g Filament" in pending
    measurement = next(line.split()[1] for line in pending.splitlines() if line.startswith("Messung "))
    retry = next(line.split(": ", 1)[1].split() for line in pending.splitlines()
                 if line.startswith("Wiederholung "))
    assert f"Messung {measurement} (pending)" in simulate(*retry, choice="\n")
    assert browser_request(path)["remaining_weight_g"] == 900
    assert "Messung verworfen." in simulate("resume", measurement, choice="v\n")
    assert browser_request(path)["remaining_weight_g"] == 900
    assert "Restmenge gespeichert." in simulate("weigh", "D0FF", "850", choice="b\n")
    changed = browser_request(path)
    assert (changed["remaining_weight_g"], changed["condition"]) == (650, "unbekannt")
    print("Simulator: NFC-Zuordnung, Suche, Berechnung, Verwerfen und Bestätigen erfolgreich.")


if __name__ == "__main__":
    main()
