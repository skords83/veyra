import json
import os
import shutil
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from app.db import Database
from app.import_ofd import import_snapshot
from app.main import create_app

FIXTURE = Path(__file__).with_name("fixtures") / "ofd"
REVISION = "dataset-v2026.12.04"
VARIANT = Path("data/sunlu/PLA/pla/black/variant.json")
BACKEND = {"use_uvloop": os.getenv("VEYRA_TEST_UVLOOP") == "1"}


class InventoryTest(unittest.TestCase):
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
        client = TestClient(create_app(self.database), backend_options=BACKEND)
        self.client = client.__enter__()
        self.addCleanup(client.__exit__, None, None, None)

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
        with TestClient(create_app(Database(self.database.path)), backend_options=BACKEND) as restarted:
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
