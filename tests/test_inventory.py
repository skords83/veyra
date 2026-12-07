import json
import os
import shutil
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from app.auth import set_password
from app.catalog import create_manual
from app.db import Database
from app.device_keys import provision, revoke
from app.import_ofd import import_snapshot
from app.main import create_app

FIXTURE = Path(__file__).with_name("fixtures") / "ofd"
REVISION = "dataset-v2026.12.04"
VARIANT = Path("data/sunlu/PLA/pla/black/variant.json")
BACKEND = {"use_uvloop": os.getenv("VEYRA_TEST_UVLOOP") == "1"}


class InventoryFixture(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.snapshot = self.root / "ofd"
        shutil.copytree(FIXTURE, self.snapshot)
        self.database = Database(self.root / "test.sqlite")
        dsn = os.getenv("VEYRA_TEST_POSTGRES_DSN")
        if dsn:
            import psycopg
            from psycopg import sql
            from psycopg.conninfo import make_conninfo

            schema = "test_" + uuid4().hex

            def execute_schema(query):
                with psycopg.connect(dsn) as connection:
                    connection.execute(sql.SQL(query).format(sql.Identifier(schema)))

            execute_schema("CREATE SCHEMA {}")
            self.addCleanup(execute_schema, "DROP SCHEMA {} CASCADE")
            environment = patch.dict(os.environ, DATABASE_URL=make_conninfo(dsn, options=f"-c search_path={schema}"))
            environment.start()
            self.addCleanup(environment.stop)
            self.database = Database()
        self.prepare_database()
        environment = patch.dict(os.environ, VEYRA_PUBLIC_ORIGIN='https://testserver')
        environment.start()
        self.addCleanup(environment.stop)
        client = TestClient(create_app(self.database), base_url='https://testserver', backend_options=BACKEND)
        self.client = client.__enter__()
        self.addCleanup(client.__exit__, None, None, None)
        set_password(self.database, 'test-admin', 'test password for admin', initialize=True)
        response = self.client.post('/auth/login', json={'username': 'test-admin', 'password': 'test password for admin'},
                                    headers={'Origin': 'https://testserver', 'X-Veyra-Login': '1'})
        self.assertEqual(response.status_code, 200)
        self.client.headers.update({'Origin': 'https://testserver', 'X-CSRF-Token': response.json()['csrf_token']})

    def prepare_database(self):
        pass

    def call(self, method, path, status, **kwargs):
        response = self.client.request(method, path, **kwargs)
        self.assertEqual(response.status_code, status, response.text)
        if response.content:
            return response.json()

    def manual(self, **fields):
        return self.call("POST", "/products", 201, json={
            "brand": "Testhersteller", "name": "Testfilament", **fields,
        })["id"]

    def spool_fields(self, product_id):
        return {"product_id": product_id, "initial_weight_g": 1000, "location": "Fach 1"}

class InventoryTest(InventoryFixture):
    def test_weight_changes_and_archive_keep_spool_and_nfc(self):
        product_id = self.manual(material="PLA")
        data = self.spool_fields(product_id)
        first, second = self.call("POST", "/spools/batch", 201, json={**data, "quantity": 2})["ids"]
        path = f"/spools/{first}"
        self.call("POST", path + "/nfc", 201, json={"uid": "04:BE:EF:23"})
        original = self.call("GET", path, 200)
        for invalid in ({"remaining_weight_g": 1001}, {"remaining_weight_g": -1}, {},
                        {"remaining_weight_g": 200, "location": "Unverändert"}):
            self.call("PATCH", path, 422, json=invalid)
        self.assertEqual(self.call("GET", path, 200), original)
        for weight in (650, None, 0):
            changed = self.call("PATCH", path, 200, json={"remaining_weight_g": weight})
            self.assertEqual(changed, {
                **original, "remaining_weight_g": weight, "updated_at": changed["updated_at"],
            })
            self.assertGreater(changed["updated_at"], original["updated_at"])
        self.assertIsNone(self.call("GET", f"/spools/{second}", 200)["remaining_weight_g"])
        self.call("POST", path + "/archive", 204)
        self.assertEqual([row["id"] for row in self.call("GET", "/spools", 200)], [second])
        archived, = self.call("GET", "/spools?archived=true", 200)
        self.assertEqual(archived, {
            **changed, "archived_at": archived["updated_at"], "updated_at": archived["updated_at"],
        })
        self.assertGreater(archived["archived_at"], changed["updated_at"])
        self.call("POST", path + "/archive", 204)
        self.assertEqual(self.call("GET", "/spools?archived=true", 200), [archived])
        self.call("PATCH", path, 404, json={"remaining_weight_g": 1})
        self.call("POST", f"/spools/{second}/nfc", 409, json={"uid": "04BEEF23"})
        self.call("POST", "/spools/missing/archive", 404)
        with self.database.connect() as db:
            tag = db.one("SELECT spool_id, ended_at FROM nfc_assignments WHERE uid = ?", ("04BEEF23",))
            self.assertEqual(tag, {"spool_id": first, "ended_at": None})

    def test_import_idempotence_and_overrides(self):
        self.assertEqual(self.call("GET", "/health", 200), {"status": "ok"})
        manual = self.manual(brand="SUNLU", name="PLA", material="PLA", color_name="Black")
        preview = import_snapshot(self.database, self.snapshot, REVISION, dry_run=True)
        self.assertEqual(preview["created"], 3)
        self.assertEqual(preview["review"][0]["similar_local_ids"], [manual])
        self.assertEqual(self.call("GET", "/products?source=ofd", 200), [])
        with self.database.connect() as db:
            self.assertEqual(db.all("SELECT id FROM import_runs"), [])
        report = import_snapshot(self.database, self.snapshot, REVISION)
        self.assertEqual(report["rejected"], [])
        self.assertEqual(report["coverage"], {
            brand: {"products": 1, "variants": 1} for brand in ("SUNLU", "eSUN 3D", "Bambu Lab")
        })
        product = self.call("GET", "/products?q=Sunlu+black&material=PLA&source=ofd", 200)[0]["id"]
        path = f"/products/{product}"
        original = self.call("GET", path, 200)
        self.assertEqual(original["provenance"]["source_path"], VARIANT.as_posix())
        self.call("PATCH", path, 200, json={"color_name": "Lokaler Name", "color_hex": None})
        self.assertEqual(import_snapshot(self.database, self.snapshot, REVISION)["unchanged"], 3)
        file = self.snapshot / VARIANT
        payload = json.loads(file.read_text())
        payload.update(name="Source update (test)", color_hex="#101010")
        file.write_text(json.dumps(payload))
        self.assertEqual(import_snapshot(self.database, self.snapshot, REVISION)["updated"], 1)
        updated = self.call("GET", path, 200)
        self.assertEqual(updated["color_name"], "Lokaler Name")
        self.assertIsNone(updated["color_hex"])
        self.assertNotEqual(updated["provenance"]["checksum"], original["provenance"]["checksum"])
        self.assertEqual(self.call("GET", f"/products/{manual}", 200)["color_name"], "Black")
        self.call("DELETE", path + "/overrides/color_name", 204)
        self.assertEqual(self.call("GET", path, 200)["color_name"], payload["name"])

    def test_duplicate_snapshot_uuid_is_rejected(self):
        original = self.snapshot / VARIANT
        payload = json.loads(original.read_text())
        payload["id"] = "duplicate_test"
        new = original.parent.parent / payload["id"] / "variant.json"
        new.parent.mkdir()
        new.write_text(json.dumps(payload))
        report = import_snapshot(self.database, self.snapshot, REVISION)
        self.assertEqual(len(report["rejected"]), 2)
        self.assertEqual(report["created"], 2)

    def test_local_color_reuses_line_and_survives_import(self):
        import_snapshot(self.database, self.snapshot, REVISION)
        imported = self.call("GET", "/products?q=Sunlu+black", 200)[0]
        original_path = f"/products/{imported['id']}"
        original = self.call("GET", original_path, 200)
        spool_id = self.call("POST", "/spools", 201, json=self.spool_fields(imported["id"]))["id"]
        spool_path = f"/spools/{spool_id}"
        spool = self.call("GET", spool_path, 200)
        path = f"/filament-products/{imported['filament_id']}/variants"
        self.call("POST", "/filament-products/missing/variants", 404, json={"color_name": "Orange"})
        self.call("POST", path, 422, json={"color_name": " "})
        self.call("POST", path, 422, json={"color_name": "Orange", "color_hex": "orange"})
        self.call("POST", path, 422, json={"color_name": "Orange", "sku": "invalid"})
        self.call("POST", path, 409, json={"color_name": " bLACK "})

        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(
                lambda name: self.client.post(path, json={"color_name": name}), ["Orange", " orange "],
            ))
        self.assertEqual(sorted(response.status_code for response in responses), [201, 409])
        local = next(response.json() for response in responses if response.status_code == 201)
        self.assertEqual(local["filament_id"], imported["filament_id"])
        self.assertEqual(local["color_name"].casefold(), "orange")
        self.assertIsNone(local["color_hex"])
        self.assertEqual(self.call("GET", "/products?source=local", 200), [local])
        local_path = f"/products/{local['id']}"
        self.call("PATCH", local_path, 422, json={"name": "Andere Linie", "color_hex": "#121212"})
        self.assertIsNone(self.call("GET", local_path, 200)["color_hex"])
        edited = self.call("PATCH", local_path, 200, json={"color_hex": "#121212"})
        self.assertIsNone(edited["provenance"])
        self.assertEqual(edited["color_hex"], "#121212")
        self.call("POST", "/spools", 201, json=self.spool_fields(local["id"]))
        self.assertEqual(self.call("GET", original_path, 200), original)
        self.assertEqual(self.call("GET", spool_path, 200), spool)
        with self.database.connect() as db:
            self.assertEqual(db.one("SELECT COUNT(*) AS count FROM manufacturers")["count"], 3)
            self.assertEqual(db.one("SELECT COUNT(*) AS count FROM filament_products")["count"], 3)

        payload = json.loads((self.snapshot / VARIANT).read_text())
        payload.update(id="orange", uuid=str(uuid4()), name="Orange", color_hex="#343434")
        new = self.snapshot / VARIANT.parent.parent / "orange" / "variant.json"
        new.parent.mkdir()
        new.write_text(json.dumps(payload))
        report = import_snapshot(self.database, self.snapshot, REVISION)
        self.assertEqual((report["created"], report["unchanged"]), (1, 3))
        self.assertEqual(report["review"], [{"path": new.relative_to(self.snapshot).as_posix(),
                                             "similar_local_ids": [local["id"]]}])
        self.assertEqual(self.call("GET", local_path, 200), edited)
        self.assertEqual(self.call("GET", original_path, 200), original)
        self.assertEqual(self.call("GET", spool_path, 200), spool)
        self.assertIsNone(self.call("PATCH", local_path, 200, json={"color_hex": None})["color_hex"])

    def test_batch_weight_location_and_restart(self):
        import_snapshot(self.database, self.snapshot, REVISION)
        result = self.call("GET", "/products?q=Jade+White", 200)
        self.assertEqual(result[0]["brand"], "Bambu Lab")
        data = self.spool_fields(result[0]["id"])
        self.call("POST", "/spools/batch", 422, json={**data, "quantity": 0})
        self.call("POST", "/spools/batch", 422, json={**data, "quantity": 3, "remaining_weight_g": 1001})
        self.call("POST", "/spools/batch", 404, json={**data, "quantity": 3, "product_id": "missing"})
        self.assertEqual(self.call("GET", "/spools", 200), [])
        ids = self.call("POST", "/spools/batch", 201, json={**data, "quantity": 3})["ids"]
        self.assertEqual(len(set(ids)), 3)
        self.assertIsNone(self.call("GET", f"/spools/{ids[0]}", 200)["remaining_weight_g"])
        updated = self.call("PUT", f"/spools/{ids[0]}", 200, json={
            **data, "remaining_weight_g": 720.5, "location": "Fach 2",
        })
        self.assertEqual(updated["remaining_weight_g"], 720.5)
        self.client.close()
        with TestClient(create_app(Database(self.database.path)), base_url="https://testserver", cookies=self.client.cookies, headers=self.client.headers, backend_options=BACKEND) as restarted:
            self.assertEqual({spool["id"] for spool in restarted.get("/spools").json()}, set(ids))
            self.assertEqual(restarted.get(f"/spools/{ids[0]}").json()["location"], "Fach 2")

    def test_nfc_conflict_replacement_and_history(self):
        ids = self.call("POST", "/spools/batch", 201, json={
            **self.spool_fields(self.manual()), "quantity": 2,
        })["ids"]
        first, second = [f"/spools/{item}" for item in ids]
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(
                lambda path: self.client.post(path + "/nfc", json={"uid": "04-Aa-bb-cC"}), [first, second],
            ))
        self.assertEqual(sorted(response.status_code for response in responses), [201, 409])
        if responses[0].status_code == 409:
            first, second = second, first
        self.call("POST", second + "/nfc", 409, json={"uid": "04AABBCC"})
        self.call("POST", first + "/nfc", 201, json={"uid": "04:FF:12:34"})
        self.call("POST", second + "/nfc", 201, json={"uid": "04aabbcc"})
        self.call("DELETE", first, 204)
        self.call("GET", first, 404)
        self.call("DELETE", second + "/nfc", 204)
        self.assertIsNone(self.call("GET", second, 200)["nfc_uid"])
        with self.database.connect() as db:
            history = db.all("SELECT * FROM nfc_assignments")
        self.assertEqual(len(history), 3)
        self.assertTrue(all(row["ended_at"] for row in history))

    def test_http_entry_points_and_literal_search(self):
        self.manual(name="100% Test")
        self.manual(name="1000 Test")
        self.assertEqual(len(self.call("GET", "/products", 200, params={"q": "100%"})), 1)
        for path in ("/", "/static/app.js", "/static/style.css", "/ofd-license"):
            self.assertEqual(self.client.get(path).status_code, 200)
        self.assertIn("SimplyPrint ApS", self.client.get("/ofd-license").text)
        self.call("POST", "/products", 422, json={"brand": " ", "name": "Test"})


class LegacyMigrationTest(InventoryFixture):
    def prepare_database(self):
        original_glob = Path.glob

        def original_migration(directory, pattern):
            return (file for file in original_glob(directory, pattern) if file.stem == "001_inventory")

        with patch.object(Path, "glob", original_migration):
            self.database.migrate()
        with self.database.connect(write=True) as db:
            product = create_manual(db, {
                "brand": "Althersteller", "name": "PLA", "material": "PLA", "color_name": None, "color_hex": None,
            })
            self.samples = {"a": " NeU ", "b": "Angebrochen", "c": "Archiviert", "d": "Reste gemischt", "e": None}
            for spool_id, value in self.samples.items():
                db.execute("""
                    INSERT INTO spools (id, variant_id, initial_weight_g, location, condition, created_at, updated_at)
                    VALUES (?, ?, 1000, 'Fach 1', ?, 'old', 'old')
                    """, (spool_id, product, value))

    def test_condition_migration_preserves_free_text_and_archive_independence(self):
        rows = {row["id"]: row for row in self.call("GET", "/spools", 200)}
        self.assertEqual({key: row["condition"] for key, row in rows.items()}, {
            "a": "neu", "b": "angebrochen", "c": "unbekannt", "d": "unbekannt", "e": "unbekannt",
        })
        self.assertEqual(rows["c"]["legacy_condition"], "Archiviert")
        self.assertEqual(rows["d"]["legacy_condition"], "Reste gemischt")
        self.assertEqual(self.call("GET", "/spools?archived=true", 200), [])
        data = self.spool_fields(rows["d"]["product_id"])
        self.call("PUT", "/spools/d", 422, json={**data, "condition": "archiviert"})
        row = self.call("PUT", "/spools/d", 200, json={**data, "condition": " NEU "})
        self.assertEqual((row["condition"], row["legacy_condition"]), ("neu", "Reste gemischt"))
        row = self.call("PATCH", "/spools/d", 200, json={"remaining_weight_g": 0})
        self.assertEqual(row["condition"], "neu")


class DeviceTest(InventoryFixture):
    prefix = "/api/devices/v1"

    def setUp(self):
        super().setUp()
        with self.database.connect(write=True) as db:
            self.device_id, self.key = provision(db, "Scale")
            _, self.other_key = provision(db, "Second scale")
        product = self.manual()
        self.spool_data = {**self.spool_fields(product), "remaining_weight_g": 950,
                           "tare_weight_g": 200, "condition": "angebrochen"}
        self.first, self.second = self.call("POST", "/spools/batch", 201, json={
            **self.spool_data, "quantity": 2,
        })["ids"]
        self.path = f"/spools/{self.first}"
        self.call("POST", self.path + "/nfc", 201, json={"uid": "ABCD"})

    def device(self, method, path, status, *, key=None, **kwargs):
        return self.call(method, self.prefix + path, status,
                         headers={"Authorization": f"Bearer {self.key if key is None else key}"}, **kwargs)

    def payload(self, gross=850):
        scan = self.device("POST", "/nfc/lookup", 200, json={"uid": "ab:cd"})
        self.assertEqual(scan["id"], self.first)
        return {"assignment_id": scan["nfc_assignment_id"], "request_id": str(uuid4()), "gross_weight_g": gross}

    def test_firmware_connection_probe_requires_valid_key(self):
        path = self.prefix + "/measurements/00000000-0000-0000-0000-000000000000"
        denied = self.client.get(path, headers={"Authorization": "Bearer invalid"})
        self.assertEqual(denied.status_code, 401)

        response = self.client.get(path, headers={"Authorization": f"Bearer {self.key}"})
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.content, b'{"detail":"Messung nicht gefunden"}')

    def test_authenticated_workflow_and_concurrent_retries(self):
        self.call("POST", self.prefix + "/nfc/lookup", 401, json={"uid": "ABCD"})
        self.device("POST", "/nfc/lookup", 401, key="unknown", json={"uid": "ABCD"})
        self.device("POST", "/nfc/lookup", 404, json={"uid": "DEAD"})
        self.call("PUT", f"{self.prefix}/spools/{self.second}/nfc", 401, json={"uid": "DEAD"})
        self.device("PUT", f"/spools/{self.second}/nfc", 409, json={"uid": "ABCD"})
        self.device("PUT", f"/spools/{uuid4()}/nfc", 404, json={"uid": "DEAD"})
        self.device("PUT", f"/spools/{self.second}/nfc", 200, json={"uid": "DEAD"})
        self.assertEqual(len(self.call("GET", "/spools", 200)), 2)
        payload = self.payload()
        self.call("POST", self.prefix + "/measurements", 401, json=payload)
        with ThreadPoolExecutor(max_workers=2) as pool:
            one, two = pool.map(lambda _: self.device("POST", "/measurements", 200, json=payload), range(2))
        self.assertEqual(one, two)
        self.assertEqual((one["tare_weight_g"], one["proposed_remaining_weight_g"], one["status"]), (200, 650, "pending"))
        self.device("POST", "/measurements", 409, json={**payload, "gross_weight_g": 851})
        self.assertEqual(self.call("GET", self.path, 200)["remaining_weight_g"], 950)
        path = f"/measurements/{one['id']}"
        self.call("POST", self.prefix + path + "/decision", 401, json={"decision": "confirm"})
        self.device("GET", path, 404, key=self.other_key)
        self.device("POST", path + "/decision", 404, key=self.other_key, json={"decision": "confirm"})
        with ThreadPoolExecutor(max_workers=2) as pool:
            one, two = pool.map(
                lambda _: self.device("POST", path + "/decision", 200, json={"decision": "confirm"}), range(2),
            )
        self.assertEqual(one, two)
        self.assertEqual((one["status"], one["previous_remaining_weight_g"]), ("confirmed", 950))
        changed = self.call("GET", self.path, 200)
        self.assertEqual((changed["remaining_weight_g"], changed["condition"]), (650, "angebrochen"))
        self.assertEqual(self.device("GET", path, 200), one)
        self.assertEqual(self.device("POST", "/measurements", 200, json=payload), one)
        self.device("POST", path + "/decision", 409, json={"decision": "discard"})
        self.assertEqual(self.call("GET", self.path, 200), changed)
        with self.database.connect(write=True) as db:
            self.assertEqual(db.one("SELECT count(*) AS n FROM device_measurements")["n"], 1)
            self.assertEqual(revoke(db, self.device_id), 1)
        self.device("GET", path, 401)

    def test_invalid_stale_and_discarded_measurements(self):
        payload = self.payload()
        for gross in (-1, 2001, 1200.01, 199.99, "850", True, None):
            self.device("POST", "/measurements", 422, json={**payload, "gross_weight_g": gross})
        for gross in ("NaN", "Infinity"):
            raw = json.dumps({**payload, "gross_weight_g": gross}).replace(f'"{gross}"', gross)
            response = self.client.post(self.prefix + "/measurements", content=raw, headers={
                "Content-Type": "application/json", "Authorization": f"Bearer {self.key}",
            })
            self.assertEqual(response.status_code, 422, response.text)
        self.device("POST", "/measurements", 404, json={**payload, "assignment_id": str(uuid4())})
        self.call("PUT", self.path, 200, json={**self.spool_data, "tare_weight_g": None})
        self.device("POST", "/measurements", 409, json=payload)
        self.call("PUT", self.path, 200, json=self.spool_data)

        item = self.device("POST", "/measurements", 200, json=payload)
        self.call("PATCH", self.path, 200, json={"remaining_weight_g": 900})
        decision = f"/measurements/{item['id']}/decision"
        self.device("POST", decision, 409, json={"decision": "confirm"})
        discarded = self.device("POST", decision, 200, json={"decision": "discard"})
        self.assertEqual(discarded["status"], "discarded")
        self.assertEqual(self.device("POST", decision, 200, json={"decision": "discard"}), discarded)

        item = self.device("POST", "/measurements", 200, json=self.payload(gross=200))
        self.assertEqual(item["proposed_remaining_weight_g"], 0)
        self.call("DELETE", self.path + "/nfc", 204)
        self.call("POST", self.path + "/nfc", 201, json={"uid": "ABCD"})
        self.device("POST", f"/measurements/{item['id']}/decision", 409, json={"decision": "confirm"})

        item = self.device("POST", "/measurements", 200, json=self.payload())
        self.call("POST", self.path + "/archive", 204)
        self.device("POST", "/nfc/lookup", 404, json={"uid": "ABCD"})
        self.device("POST", f"/measurements/{item['id']}/decision", 404, json={"decision": "confirm"})
        row, = self.call("GET", "/spools?archived=true", 200)
        self.assertEqual(row["remaining_weight_g"], 900)

    @unittest.skipIf(os.getenv("VEYRA_TEST_POSTGRES_DSN"), "PostgreSQL restore runs via pg_dump/pg_restore")
    def test_sqlite_backup_and_restore(self):
        item = self.device("POST", "/measurements", 200, json=self.payload())
        path = f"/measurements/{item['id']}"
        confirmed = self.device("POST", path + "/decision", 200, json={"decision": "confirm"})
        restored = self.root / "restored.sqlite"
        with closing(sqlite3.connect(self.database.path)) as source, closing(sqlite3.connect(restored)) as target:
            source.backup(target)
            self.assertEqual(target.execute("PRAGMA integrity_check").fetchone(), ("ok",))
            self.assertEqual(target.execute("PRAGMA foreign_key_check").fetchall(), [])
        with TestClient(create_app(Database(restored)), base_url="https://testserver", cookies=self.client.cookies, headers=self.client.headers, backend_options=BACKEND) as client:
            self.assertEqual(client.get(self.prefix + path, headers={"Authorization": f"Bearer {self.key}"}).json(),
                             confirmed)
            self.assertEqual(client.get(self.path).json()["remaining_weight_g"], 650)
