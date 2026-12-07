from fastapi.testclient import TestClient

from app.import_ofd import import_snapshot
from app.main import create_app
from test_inventory import BACKEND, REVISION, InventoryFixture

SETTINGS = "/settings/filament-brands"


class SettingsTest(InventoryFixture):
    def setUp(self):
        super().setUp()
        import_snapshot(self.database, self.snapshot, REVISION)
        self.manual(brand="Lokale Marke", name="PLA", material="PLA")
        self.ids = {brand["name"]: brand["id"] for brand in self.call("GET", "/manufacturers", 200)}

    def save(self, *brands):
        ids = sorted(self.ids[brand] for brand in brands)
        self.assertEqual(self.call("PUT", SETTINGS, 200, json={"manufacturer_ids": ids}),
                         {"manufacturer_ids": ids})
        return ids

    def test_persistence_removal_and_invalid_ids(self):
        self.assertEqual(self.call("GET", SETTINGS, 200), {"manufacturer_ids": []})
        ids = self.save("SUNLU", "Lokale Marke")
        self.call("PUT", SETTINGS, 422, json={"manufacturer_ids": [ids[0], "missing"]})
        with TestClient(create_app(self.database), base_url="https://testserver", cookies=self.client.cookies, headers=self.client.headers, backend_options=BACKEND) as restarted:
            self.assertEqual(restarted.get(SETTINGS).json(), {"manufacturer_ids": ids})
        self.save("Lokale Marke")
        with self.database.connect(write=True) as db:
            db.execute("INSERT INTO manufacturers (id, name) VALUES (?, ?)", ("obsolete", "Obsolete"))
        self.call("PUT", SETTINGS, 200, json={"manufacturer_ids": ["obsolete"]})
        with self.database.connect(write=True) as db:
            db.execute("DELETE FROM manufacturers WHERE id = ?", ("obsolete",))
        self.assertEqual(self.call("GET", SETTINGS, 200), {"manufacturer_ids": []})
        self.save()

    def products(self, count, **params):
        response = self.client.get("/products", params={"include_total": True, **params})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(int(response.headers["X-Total-Count"]), count)
        return response.json()

    def test_scope_global_search_filtered_pagination_and_local_colors(self):
        entire = self.products(4)
        sunlu = next(product for product in entire if product["brand"] == "SUNLU")
        local = self.call("POST", f"/filament-products/{sunlu['filament_id']}/variants", 201,
                          json={"color_name": "Testorange"})
        ids = self.save("SUNLU", "Lokale Marke")
        preferred = self.products(3, scope="preferred", q=" ")
        self.assertEqual({row["manufacturer_id"] for row in preferred}, set(ids))
        self.assertIn(local["id"], {row["id"] for row in preferred})
        self.assertTrue(all(row["preferred"] is True for row in preferred))
        self.assertEqual(len(self.products(5, scope="all")), 5)

        results = self.products(1, scope="preferred", q="Jade White", brand="Bambu Lab",
                                source="ofd", material="PLA")
        self.assertEqual(results[0]["brand"], "Bambu Lab")
        self.assertIs(results[0]["preferred"], False)
        for filters in ({"brand": "SUNLU"}, {"source": "local"}, {"material": "PETG"}):
            self.assertEqual(self.products(0, scope="preferred", q="Jade White", **filters), [])
        self.assertEqual(self.products(1, scope="preferred", q="Testorange", source="local")[0]["id"],
                         local["id"])

        first = self.products(5, q="PLA", limit=2)
        second = self.products(5, q="PLA", limit=2, offset=2)
        last = self.products(5, q="PLA", limit=2, offset=4)
        self.assertEqual([len(first), len(second), len(last)], [2, 2, 1])
        self.assertEqual(len({row["id"] for row in first + second + last}), 5)
        self.assertEqual(self.products(5, q="PLA", offset=100), [])
        self.assertEqual(self.call("GET", SETTINGS, 200), {"manufacturer_ids": ids})
