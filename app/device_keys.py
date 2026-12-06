"""Provision and revoke device credentials through local database access."""
import argparse
import secrets

from .db import Database, new_id, timestamp
from .devices import key_hash


def provision(db, name):
    device_id = new_id()
    secret = secrets.token_urlsafe(32)
    db.execute("INSERT INTO device_keys (id, name, secret_hash, created_at) VALUES (?, ?, ?, ?)",
               (device_id, name, key_hash(secret), timestamp()))
    return device_id, secret


def revoke(db, device_id):
    return db.execute("UPDATE device_keys SET revoked_at = ? WHERE id = ? AND revoked_at IS NULL",
                      (timestamp(), device_id)).rowcount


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
            for device in db.all("SELECT id, name, revoked_at FROM device_keys ORDER BY created_at"):
                print(device["id"], device["name"], device["revoked_at"] or "aktiv", sep="\t")
    if args.command == "create":
        print(f"Geräte-ID: {device_id}\nGeräteschlüssel: {secret}")


if __name__ == "__main__":
    main()
