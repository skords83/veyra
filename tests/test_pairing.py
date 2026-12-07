import os
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from app.devices import key_hash
from test_inventory import InventoryFixture

PUBLIC = 'https://testserver/api/pairing/v1'
ADMIN = '/settings/pairing/approve'


class PairingTest(InventoryFixture):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, VEYRA_PAIRING_ENABLED='1')
        env.start()
        self.addCleanup(env.stop)

    def start(self):
        response = self.client.post(PUBLIC + '/requests')
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(response.headers['cache-control'], 'no-store')
        return response.json()

    def claim(self, grant):
        return self.client.post(PUBLIC + '/claim', headers={'Authorization': 'Bearer ' + grant['token']})

    def approve(self, grant):
        return self.client.post(ADMIN, json={'code': grant['code'], 'name': 'Werkstatt'})

    def test_complete_flow_persists_only_hash_and_one_delivery(self):
        grant = self.start()
        self.assertEqual(self.claim(grant).status_code, 202)
        with self.database.connect() as db:
            row = db.one('SELECT * FROM device_pairings')
            self.assertEqual(row['secret_hash'], key_hash(grant['token']))
            self.assertNotIn(grant['token'], str(row))
            self.assertEqual(db.one('SELECT COUNT(*) AS n FROM devices')['n'], 0)
        approved = self.approve(grant)
        self.assertEqual(approved.status_code, 200)
        self.assertNotIn('api_key', approved.text)
        self.assertEqual(self.approve(grant).status_code, 409)
        with ThreadPoolExecutor(max_workers=2) as pool:
            claims = list(pool.map(lambda _: self.claim(grant), range(2)))
        self.assertEqual(sorted(r.status_code for r in claims), [200, 410])
        result = next(r for r in claims if r.status_code == 200)
        self.assertEqual(result.headers['cache-control'], 'no-store')
        key = result.json()['api_key']
        self.assertNotIn(key, str(grant))
        self.database.migrate()  # grant and credential survive reconnection/restart
        response = self.client.get('/api/devices/v1/measurements/00000000-0000-0000-0000-000000000000',
                                   headers={'Authorization': 'Bearer ' + key})
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json(), {'detail': 'Messung nicht gefunden'})
        self.assertEqual(self.claim(grant).status_code, 410)
        with self.database.connect() as db:
            self.assertNotIn(key, str(db.all('SELECT * FROM device_keys')))
            self.assertEqual(db.one('SELECT COUNT(*) AS n FROM devices')['n'], 1)

    def test_expiry_before_and_after_confirmation_and_wrong_proof(self):
        for approved in (False, True):
            with patch('app.pairing.time.time', return_value=1000):
                grant = self.start()
                if approved:
                    self.assertEqual(self.approve(grant).status_code, 200)
            with patch('app.pairing.time.time', return_value=1300):
                self.assertEqual(self.claim(grant).status_code, 410)
                self.assertEqual(self.approve(grant).status_code, 409)
        self.assertEqual(self.claim({'token': 'x' * 43}).status_code, 401)
        self.assertEqual(self.claim({'token': grant['code']}).status_code, 401)
        self.assertEqual(self.client.post(PUBLIC + '/claim').status_code, 401)

    def test_boundaries_disabled_transport_csrf_and_validation(self):
        grant = self.start()
        for headers in ({'Authorization': 'Bearer ' + grant['token']},
                        {'Origin': 'https://evil.example'}, {'Sec-Fetch-Site': 'cross-site'}):
            response = self.client.post(ADMIN, json={'name': 'No', 'code': grant['code']}, headers=headers)
            self.assertEqual(response.status_code, 403)
        self.assertEqual(self.client.post('http://testserver/api/pairing/v1/requests').status_code, 400)
        self.assertEqual(self.client.post(PUBLIC + '/approve', json={'code': grant['code'], 'name': 'No'}).status_code, 404)
        for data in ({'code': grant['code'], 'name': ' '}, {'code': '../bad', 'name': 'No'},
                     {'code': grant['code'], 'name': 'No', 'type_id': 'printer'}):
            self.assertEqual(self.client.post(ADMIN, json=data).status_code, 422)
        with patch.dict(os.environ, VEYRA_PAIRING_ENABLED='0'):
            self.assertEqual(self.client.post(PUBLIC + '/requests').status_code, 503)
            self.assertEqual(self.claim(grant).status_code, 503)
            self.assertEqual(self.approve(grant).status_code, 503)

    def test_capacity_rate_limit_and_cleanup(self):
        with patch('app.pairing.time.time', return_value=1000):
            for _ in range(12):
                self.start()
            self.assertEqual(self.client.post(PUBLIC + '/requests').status_code, 429)
        with patch('app.pairing.time.time', return_value=1301):
            self.start()
        with self.database.connect() as db:
            self.assertEqual(db.one('SELECT COUNT(*) AS n FROM device_pairings')['n'], 1)

    def test_repair_does_not_silently_revoke_other_device(self):
        first = self.start()
        self.approve(first)
        old = self.claim(first).json()
        second = self.start()
        self.approve(second)
        new = self.claim(second).json()
        self.assertNotEqual(old['api_key'], new['api_key'])
        self.assertNotEqual(old['device_id'], new['device_id'])
        self.call('POST', '/settings/devices/' + old['device_id'] + '/revoke', 200)
        for key, status in ((old['api_key'], 401), (new['api_key'], 404)):
            self.call('GET', '/api/devices/v1/measurements/00000000-0000-0000-0000-000000000000', status,
                      headers={'Authorization': 'Bearer ' + key})
