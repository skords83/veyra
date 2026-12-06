"""Provision and revoke device credentials through local database access."""
import argparse
import secrets

from .db import Database, new_id, timestamp
from .devices import key_hash


def provision(db, name):
    name = name.strip()
    if not 1 <= len(name) <= 120:
        raise ValueError("Name muss 1 bis 120 Zeichen lang sein")
    device_id = new_id()
    now = timestamp()
    db.execute("INSERT INTO devices (id, name, type_id, created_at) VALUES (?, ?, 'filament_scale', ?)",
               (device_id, name, now))
    db.execute("INSERT INTO device_connections (id, device_id, method_id, created_at) "
               "VALUES (?, ?, 'veyra_api_key', ?)", (device_id, device_id, now))
    secret = secrets.token_urlsafe(32)
    db.execute("INSERT INTO device_keys (id, name, secret_hash, created_at, connection_id) VALUES (?, ?, ?, ?, ?)",
               (device_id, name, key_hash(secret), now, device_id))
    return device_id, secret


def revoke(db, device_id):
    now = timestamp()
    changed = db.execute("UPDATE devices SET revoked_at = ? WHERE id = ? AND revoked_at IS NULL",
                         (now, device_id)).rowcount
    db.execute("UPDATE device_connections SET revoked_at = ? WHERE device_id = ? AND revoked_at IS NULL",
               (now, device_id))
    db.execute("UPDATE device_keys SET revoked_at = ? WHERE revoked_at IS NULL AND connection_id IN "
               "(SELECT id FROM device_connections WHERE device_id = ?)", (now, device_id))
    return changed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("create").add_argument("name")
    commands.add_parser("revoke").add_argument("device_id")
    commands.add_parser("list")
    args = parser.parse_args()
    if args.command == "create" and not 1 <= len(args.name.strip()) <= 120:
        parser.error("Name muss 1 bis 120 Zeichen lang sein")
    database = Database.from_env()
    database.migrate()
    with database.connect(write=args.command != "list") as db:
        if args.command == "create":
            device_id, secret = provision(db, args.name.strip())
        elif args.command == "revoke":
            if not revoke(db, args.device_id):
                parser.error("Kein aktiver Schlüssel mit dieser ID gefunden")
        else:
            for device in db.all("SELECT id, name, revoked_at FROM devices ORDER BY created_at"):
                print(device["id"], device["name"], device["revoked_at"] or "aktiv", sep="\t")
    if args.command == "create":
        print(f"Geräte-ID: {device_id}\nGeräteschlüssel: {secret}")


if __name__ == "__main__":
    main()
