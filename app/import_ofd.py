"""Import an explicitly acquired OFD source checkout. Run with python -m app.import_ofd."""
import argparse
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from uuid import UUID

from .catalog import CATALOG
from .db import Database, new_id, timestamp

SOURCE_URL = "https://github.com/SimplyPrint/open-filament-database"


def read_entity(path, slug, name_length):
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or raw.get("id") != slug:
        raise ValueError(f"{path.name}: ID weicht vom Ordnernamen ab")
    name = raw.get("name")
    if not isinstance(name, str) or not name.strip() or len(name) > name_length:
        raise ValueError(f"{path.name}: ungültiger Name")
    raw["uuid"] = str(UUID(raw["uuid"]))
    return raw


def stage(root):
    data = root / "data"
    if not (root / "LICENSE").is_file() or not data.is_dir():
        raise ValueError("OFD-Quell-Snapshot mit data/ und LICENSE erwartet")
    rows, rejected = [], []
    for path in sorted(data.glob("*/*/*/*/variant.json")):
        brand, material, product, color, _ = path.relative_to(data).parts
        relative = path.relative_to(root).as_posix()
        try:
            maker = read_entity(data / brand / "brand.json", brand, 150)
            line = read_entity(data / brand / material / product / "filament.json", product, 250)
            variant = read_entity(path, color, 150)
            family = json.loads((data / brand / material / "material.json").read_text(encoding="utf-8"))
            if family["material"] != material or not 1 <= len(material) <= 100:
                raise ValueError("Material weicht vom Ordnernamen ab")
            hex_value = variant.get("color_hex")
            colors = hex_value if isinstance(hex_value, list) else [hex_value]
            if not colors or any(
                not isinstance(value, str) or not re.fullmatch(r"#[a-fA-F0-9]{6}", value)
                for value in colors
            ):
                raise ValueError("ungültige Farbcodes")
            moved_from = variant.get("moved_from", [])
            if not isinstance(moved_from, list):
                raise ValueError("ungültige frühere UUIDs")
            rows.append({
                "brand_id": maker["uuid"], "brand": maker["name"],
                "product_id": line["uuid"], "name": line["name"], "material": material,
                "variant_id": variant["uuid"], "color_name": variant["name"],
                "color_hex": colors[0] if len(colors) == 1 else None,
                "moved_from": [str(UUID(value)) for value in moved_from],
                "path": relative,
                "checksum": hashlib.sha256(json.dumps(
                    [maker, family, line, variant], sort_keys=True, ensure_ascii=False
                ).encode()).hexdigest(),
            })
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            reason = error.strerror if isinstance(error, OSError) else str(error)
            rejected.append({"path": relative, "reason": reason})
    if not rows and not rejected:
        raise ValueError("Keine variant.json-Dateien im OFD-Quellformat gefunden")
    return rows, rejected


def identity(item):
    return tuple((item[field] or "").strip().casefold() for field in ("brand", "name", "material", "color_name"))


def upsert(db, row, revision, now, existing):
    manufacturer_id = "ofd:" + row["brand_id"]
    filament_id = "ofd:" + row["product_id"]
    variant_id = "ofd:" + row["variant_id"]
    db.execute(
        """INSERT INTO manufacturers (id, name) VALUES (?, ?)
           ON CONFLICT (id) DO UPDATE SET name = excluded.name""",
        (manufacturer_id, row["brand"]),
    )
    db.execute(
        """INSERT INTO filament_products (id, manufacturer_id, name, material) VALUES (?, ?, ?, ?)
           ON CONFLICT (id) DO UPDATE SET manufacturer_id = excluded.manufacturer_id,
           name = excluded.name, material = excluded.material""",
        (filament_id, manufacturer_id, row["name"], row["material"]),
    )
    db.execute(
        """INSERT INTO variants VALUES (?, ?, ?, ?, 'ofd')
           ON CONFLICT (id) DO UPDATE SET filament_id = excluded.filament_id,
           color_name = excluded.color_name, color_hex = excluded.color_hex""",
        (variant_id, filament_id, row["color_name"], row["color_hex"]),
    )
    db.execute(
        """INSERT INTO source_records VALUES ('ofd', ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT (source, external_id) DO UPDATE SET revision = excluded.revision,
           source_path = excluded.source_path, checksum = excluded.checksum,
           fetched_at = excluded.fetched_at, updated_at = excluded.updated_at""",
        (row["variant_id"], variant_id, revision, row["path"], row["checksum"], now,
         now if not existing or existing["checksum"] != row["checksum"] else existing["updated_at"]),
    )


def import_snapshot(database, root, revision, dry_run=False):
    if not re.fullmatch(r"[a-zA-Z0-9._-]{1,100}", revision):
        raise ValueError("Revision muss ein OFD-Tag oder ein Commit-Hash sein")
    rows, rejected = stage(root)
    variant_ids = Counter(row["variant_id"] for row in rows)
    brands, products = defaultdict(set), defaultdict(set)
    for row in rows:
        brands[row["brand_id"]].add(row["brand"])
        products[row["product_id"]].add((row["brand_id"], row["name"], row["material"]))
    report = {
        "source": SOURCE_URL, "revision": revision, "dry_run": dry_run, "created": 0,
        "updated": 0, "unchanged": 0, "rejected": rejected, "review": [], "coverage": {},
    }
    with database.connect(write=True) as db:
        records = {row["external_id"]: row for row in db.all("SELECT * FROM source_records WHERE source = 'ofd'")}
        names = defaultdict(set)
        for item in db.all(CATALOG):
            names[identity(item)].add(item["id"])
        coverage = defaultdict(lambda: {"products": set(), "variants": 0})
        now = timestamp()
        for row in rows:
            external_id = row["variant_id"]
            if (variant_ids[external_id] > 1 or len(brands[row["brand_id"]]) > 1
                    or len(products[row["product_id"]]) > 1):
                rejected.append({"path": row["path"], "reason": "Widersprüchliche oder doppelte OFD-UUID"})
                continue
            predecessors = sorted(set(row["moved_from"]) & records.keys())
            if predecessors:
                report["review"].append({"path": row["path"], "former_uuids": predecessors})
                continue
            variant_id = "ofd:" + external_id
            matching = sorted(names[identity(row)] - {variant_id})
            if matching:
                report["review"].append({"path": row["path"], "similar_local_ids": matching})
            names[identity(row)].add(variant_id)
            counts = coverage[row["brand"]]
            counts["products"].add(row["product_id"])
            counts["variants"] += 1
            existing = records.get(external_id)
            if not existing:
                report["created"] += 1
            elif (existing["checksum"], existing["revision"], existing["source_path"]) == (
                row["checksum"], revision, row["path"]
            ):
                report["unchanged"] += 1
                continue
            else:
                report["updated"] += 1
            if not dry_run:
                upsert(db, row, revision, now, existing)
        report["coverage"] = {
            brand: {"products": len(counts["products"]), "variants": counts["variants"]}
            for brand, counts in sorted(coverage.items())
        }
        if not dry_run:
            db.execute("INSERT INTO import_runs VALUES (?, ?, ?, ?)", (new_id(), revision, now, json.dumps(report)))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--revision", required=True, help="OFD-Tag oder Commit des Snapshots")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    database = Database.from_env()
    try:
        # The same schema is supplied by the app's startup before dry-run.
        if not args.dry_run:
            database.migrate()
        report = import_snapshot(database, args.snapshot, args.revision, args.dry_run)
    except (OSError, ValueError) as error:
        parser.exit(2, f"{error}\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 2 if report["rejected"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
