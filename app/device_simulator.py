"""Simulate an NFC reader and scale using the Veyra device API."""
import argparse
import getpass
import json
import os
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import UUID, uuid4


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def api_client(base_url, key):
    opener = build_opener(NoRedirect())
    endpoint = base_url.rstrip("/") + "/api/devices/v1"

    def request(path, data=None, method=None):
        headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        body = None if data is None else json.dumps(data).encode()
        with opener.open(Request(endpoint + path, data=body, headers=headers, method=method), timeout=10) as response:
            return json.load(response)

    return request


def show_measurement(request, measurement):
    print(f"Messung {measurement['id']} ({measurement['status']})")
    print(f"{measurement['gross_weight_g']:g} g brutto − {measurement['tare_weight_g']:g} g Leergewicht "
          f"= {measurement['proposed_remaining_weight_g']:g} g Filament")
    if measurement["status"] != "pending":
        return
    try:
        answer = input("[b]estätigen, [v]erwerfen, Eingabetaste für später: ").strip().lower()
    except EOFError:
        return
    decision = {"b": "confirm", "v": "discard"}.get(answer)
    if decision:
        result = request(f"/measurements/{measurement['id']}/decision", {"decision": decision})
        print("Restmenge gespeichert." if result["status"] == "confirmed" else "Messung verworfen.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8787")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("lookup").add_argument("uid")
    assign = commands.add_parser("assign")
    assign.add_argument("spool_id", type=UUID)
    assign.add_argument("uid")
    weigh = commands.add_parser("weigh")
    weigh.add_argument("uid")
    weigh.add_argument("gross", type=float)
    retry = commands.add_parser("retry")
    retry.add_argument("assignment_id", type=UUID)
    retry.add_argument("gross", type=float)
    retry.add_argument("request_id", type=UUID)
    commands.add_parser("resume").add_argument("measurement_id", type=UUID)
    args = parser.parse_args()
    base = urlsplit(args.url)
    if base.scheme not in {"http", "https"} or not base.hostname or base.username or base.password or base.query or base.fragment:
        parser.error("HTTP(S)-Basis-URL ohne Zugangsdaten, Query oder Fragment erforderlich")
    key = os.getenv("VEYRA_DEVICE_KEY") or getpass.getpass("Geräteschlüssel: ")
    request = api_client(args.url, key)
    try:
        if args.command == "assign":
            result = request(f"/spools/{args.spool_id}/nfc", {"uid": args.uid}, method="PUT")
            print(f"NFC {result['uid']} mit Spule {result['spool_id']} verbunden.")
        elif args.command == "resume":
            show_measurement(request, request(f"/measurements/{args.measurement_id}"))
        else:
            if args.command == "retry":
                assignment_id, request_id = str(args.assignment_id), str(args.request_id)
            else:
                spool = request("/nfc/lookup", {"uid": args.uid})
                print(f"{spool['product']} · {spool['color'] or 'Farbe unbekannt'} · {spool['location']}")
                print(f"Spule {spool['id']}")
                if args.command == "lookup":
                    return
                assignment_id, request_id = spool["nfc_assignment_id"], str(uuid4())
            print(f"Wiederholung bei Verbindungsfehler: retry {assignment_id} {args.gross} {request_id}", flush=True)
            measurement = request("/measurements", {
                "assignment_id": assignment_id, "request_id": request_id, "gross_weight_g": args.gross,
            })
            show_measurement(request, measurement)
    except HTTPError as error:
        try:
            detail = json.load(error).get("detail", error.reason)
        except (ValueError, AttributeError):
            detail = error.reason
        parser.exit(1, f"HTTP {error.code} · {detail}\n")
    except (URLError, TimeoutError) as error:
        parser.exit(1, f"Verbindung fehlgeschlagen · {error}\n")


if __name__ == "__main__":
    main()
