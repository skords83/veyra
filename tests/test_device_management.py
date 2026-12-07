from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from app.catalog import create_manual
from app.devices import key_hash
from test_inventory import InventoryFixture

PATH = '/settings/devices'


class DeviceManagementTest(InventoryFixture):
    def register(self, name='Werkstattwaage'):
        response = self.client.post(PATH, json={'name': name})
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(response.headers['cache-control'], 'no-store')
        return response.json()

    def test_registration_rename_revoke_and_no_secret_disclosure(self):
        result = self.register('  Werkstatt  ')
        device, secret = result['device'], result['api_key']
        self.assertGreaterEqual(len(secret), 43)
        self.assertEqual(device['name'], 'Werkstatt')
        self.assertEqual(device['type_id'], 'filament_scale')
        self.assertEqual(device['connections'][0]['method_id'], 'veyra_api_key')
        auth = {'Authorization': f'Bearer {secret}'}
        self.call('POST', '/api/devices/v1/nfc/lookup', 404, headers=auth, json={'uid': 'AABB'})
        with self.database.connect() as db:
            stored = db.one('SELECT * FROM device_keys WHERE id = ?', (device['id'],))
            self.assertEqual(stored['secret_hash'], key_hash(secret))
            self.assertNotIn(secret, str(stored))
        endpoint = PATH + '/' + device['id']
        renamed = self.call('PATCH', endpoint, 200, json={'name': 'Neue Waage'})
        self.assertEqual(renamed['name'], 'Neue Waage')
        self.call('POST', '/api/devices/v1/nfc/lookup', 404, headers=auth, json={'uid': 'AABB'})
        revoked = self.call('POST', endpoint + '/revoke', 200)
        self.assertEqual(revoked['status'], 'revoked')
        self.assertIsNotNone(revoked['connections'][0]['revoked_at'])
        self.assertEqual(self.call('POST', endpoint + '/revoke', 200), revoked)
        self.call('POST', '/api/devices/v1/nfc/lookup', 401, headers=auth, json={'uid': 'AABB'})
        for response in (self.client.get(PATH), self.client.patch(endpoint, json={'name': 'Archivwaage'})):
            self.assertEqual(response.headers['cache-control'], 'no-store')
            self.assertNotIn(secret, response.text)
            self.assertNotIn('secret_hash', response.text)
            self.assertNotIn('"api_key":', response.text)
        self.assertNotEqual(self.register()['api_key'], secret)

    def test_validation_and_administrative_boundary(self):
        result = self.register()
        endpoint = PATH + '/' + result['device']['id']
        for data in ({}, {'name': ' '}, {'name': 'a' * 121}, {'name': None},
                     {'name': 'Printer', 'type_id': 'printer'},
                     {'name': 'Other', 'connection_method': 'mqtt'}):
            self.call('POST', PATH, 422, json=data)
            self.call('PATCH', endpoint, 422, json=data)
        self.call('PATCH', PATH + '/invalid', 422, json={'name': 'Test'})
        self.call('PATCH', PATH + '/' + str(uuid4()), 404, json={'name': 'Test'})
        self.call('POST', PATH + '/' + str(uuid4()) + '/revoke', 404)
        for headers in ({'Authorization': 'Bearer ' + result['api_key']},
                        {'Authorization': 'Bearer invalid'}, {'Origin': 'https://foreign.example'},
                        {'Sec-Fetch-Site': 'cross-site'}):
            for method, path, body in [('GET', PATH, None), ('POST', PATH, {'name': 'Denied'}),
                                       ('PATCH', endpoint, {'name': 'Denied'}),
                                       ('POST', endpoint + '/revoke', None)]:
                self.call(method, path, 403, headers=headers, json=body)
        self.call('POST', PATH, 201, headers={'Origin': 'https://testserver'}, json={'name': 'Allowed'})
        for suffix in ('/settings/devices', '/devices', '/devices/' + result['device']['id'] + '/revoke'):
            self.call('POST', '/api/devices/v1' + suffix, 404,
                      headers={'Authorization': 'Bearer ' + result['api_key']}, json={'name': 'Denied'})
        self.assertEqual(self.call('GET', PATH, 200)[-1]['name'], 'Werkstattwaage')

    def test_identity_without_credentials_and_extensible_connection_methods(self):
        identity, connection = str(uuid4()), str(uuid4())
        with self.database.connect(write=True) as db:
            db.execute("INSERT INTO devices VALUES (?, 'Future printer', 'printer', 'now', NULL)", (identity,))
        item = self.call('GET', PATH, 200)[0]
        self.assertEqual(item['connections'], [])
        with self.database.connect(write=True) as db:
            db.execute("INSERT INTO connection_methods VALUES ('test_adapter', 'Test adapter')")
            db.execute("INSERT INTO device_connections VALUES (?, ?, 'test_adapter', 'now', NULL)",
                       (connection, identity))
            self.assertEqual(db.one('SELECT COUNT(*) AS n FROM device_keys')['n'], 0)
        self.call('PATCH', PATH + '/' + identity, 200, json={'name': 'Renamed'})
        revoked = self.call('POST', PATH + '/' + identity + '/revoke', 200)
        self.assertIsNotNone(revoked['connections'][0]['revoked_at'])


class DeviceMigrationTest(InventoryFixture):
    def prepare_database(self):
        original = Path.glob
        with patch.object(Path, 'glob', lambda folder, pattern: (
                file for file in original(folder, pattern) if file.stem < '004')):
            self.database.migrate()
        self.active, self.revoked, self.measurement = (str(uuid4()) for _ in range(3))
        self.secret = 'existing-device-secret'
        with self.database.connect(write=True) as db:
            for identity, secret, revoked in ((self.active, self.secret, None),
                                              (self.revoked, 'revoked-secret', 'old-revoke')):
                db.execute('INSERT INTO device_keys VALUES (?, ?, ?, ?, ?)',
                           (identity, 'Legacy scale', key_hash(secret), 'old-created', revoked))
            product = create_manual(db, {'brand': 'Test', 'name': 'PLA', 'material': None, 'color_name': None, 'color_hex': None})
            spool, assignment = str(uuid4()), str(uuid4())
            db.execute("""INSERT INTO spools (id, variant_id, initial_weight_g, location, condition,
                          created_at, updated_at) VALUES (?, ?, 1000, 'Test', 'neu', 'old', 'old')""",
                       (spool, product))
            db.execute("INSERT INTO nfc_assignments (id, spool_id, uid, assigned_at) VALUES (?, ?, 'AABB', 'old')",
                       (assignment, spool))
            db.execute("""INSERT INTO device_measurements (id, device_id, request_id, spool_id, assignment_id,
                          gross_weight_g, tare_weight_g, proposed_remaining_weight_g, spool_updated_at,
                          created_at, status) VALUES (?, ?, ?, ?, ?, 850, 200, 650, 'old', 'old', 'pending')""",
                       (self.measurement, self.active, str(uuid4()), spool, assignment))
            self.old_measurement = db.one('SELECT * FROM device_measurements')
            self.old_keys = db.all('SELECT * FROM device_keys ORDER BY id')

    def test_upgrade_preserves_keys_ids_revocation_and_measurements(self):
        self.database.migrate()  # repeat migration is harmless
        devices = {d['id']: d for d in self.call('GET', PATH, 200)}
        self.assertEqual(devices[self.revoked]['revoked_at'], 'old-revoke')
        self.assertEqual(devices[self.active]['created_at'], 'old-created')
        with self.database.connect() as db:
            self.assertEqual(db.one('SELECT * FROM device_measurements'), self.old_measurement)
            keys = db.all('SELECT id, name, secret_hash, created_at, revoked_at FROM device_keys ORDER BY id')
            self.assertEqual(keys, self.old_keys)
        path = '/api/devices/v1/measurements/' + self.measurement
        auth = {'Authorization': 'Bearer ' + self.secret}
        self.call('GET', path, 200, headers=auth)
        self.call('GET', path, 401, headers={'Authorization': 'Bearer revoked-secret'})
        self.call('PATCH', PATH + '/' + self.active, 200, json={'name': 'Renamed legacy'})
        self.call('GET', path, 200, headers=auth)
        self.call('POST', PATH + '/' + self.active + '/revoke', 200)
        self.call('GET', path, 401, headers=auth)
        with self.database.connect() as db:
            self.assertEqual(db.one('SELECT * FROM device_measurements'), self.old_measurement)
