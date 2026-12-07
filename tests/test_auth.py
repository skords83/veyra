import os
import time
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from fastapi.testclient import TestClient
from app.auth import COOKIE, HASHER, digest, set_password
from app.main import create_app
from test_inventory import InventoryFixture


class AuthTest(InventoryFixture):
    def login(self, password='test password for admin', **headers):
        return self.client.post('/auth/login', json={'username': 'test-admin', 'password': password},
                                headers={'X-Veyra-Login': '1', **headers})

    def test_login_cookie_hash_session_logout_and_replay(self):
        old = self.client.cookies.get(COOKIE)
        response = self.login()
        self.assertEqual(response.status_code, 200)
        cookie = response.headers['set-cookie']
        for flag in ('HttpOnly', 'Secure', 'SameSite=strict', 'Path=/'):
            self.assertIn(flag, cookie)
        token = self.client.cookies.get(COOKIE)
        self.assertNotEqual(token, old)
        with self.database.connect() as db:
            rows = db.all('SELECT * FROM admin_sessions')
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]['token_hash'], digest(token))
            self.assertNotIn(token, str(rows))
            self.assertTrue(db.one('SELECT password_hash FROM admin_account')['password_hash'].startswith('$argon2id$'))
        self.client.headers['X-CSRF-Token'] = response.json()['csrf_token']
        self.call('GET', '/auth/session', 200)
        self.call('POST', '/auth/logout', 200)
        self.assertNotIn(COOKIE, self.client.cookies)
        self.client.cookies.set(COOKIE, token)
        self.call('GET', '/spools', 401)

    def test_anonymous_default_deny_and_device_bearer(self):
        self.client.cookies.clear()
        for method, path in [('GET', '/products'), ('POST', '/products'), ('GET', '/spools'),
                             ('PATCH', '/spools/unknown'), ('GET', '/settings/filament-brands'),
                             ('POST', '/settings/pairing/approve'), ('GET', '/settings/devices'),
                             ('GET', '/settings/firmware'), ('GET', '/static/index.html'),
                             ('GET', '/docs'), ('GET', '/openapi.json')]:
            self.call(method, path, 401)
            self.call(method, path, 403, headers={'Authorization': 'Bearer device-key'})
        # Keep the default-deny contract checked as administrative routes grow.
        for route in self.client.app.routes:
            path = getattr(route, 'path', '')
            if path.startswith(('/auth/', '/api/devices/v1/', '/api/pairing/v1/')) or path in {
                    '/', '/login', '/health', '/ofd-license', '/static'}:
                continue
            for method in getattr(route, 'methods', ()):
                self.call(method, path, 401)
        self.assertEqual(self.client.get('/', follow_redirects=False).headers['location'], '/login')
        self.assertEqual(self.client.get('/login').status_code, 200)
        self.call('GET', '/health', 200)
        self.call('GET', '/spools', 401, headers={'X-Veyra-Ota-Admin': 'spoof', 'X-Veyra-Ota-User': 'admin',
                                              'X-Forwarded-User': 'admin'})

    def test_expiry_reset_and_disabled_docs(self):
        self.call('GET', '/docs', 404)
        self.call('GET', '/openapi.json', 404)
        with self.database.connect(write=True) as db:
            db.execute('UPDATE admin_sessions SET expires_at = ?', (int(time.time()) - 1,))
        self.call('GET', '/auth/session', 401)
        self.assertEqual(self.login().status_code, 200)
        set_password(self.database, 'test-admin', 'a replacement password')
        self.call('GET', '/spools', 401)
        self.assertEqual(self.login().status_code, 401)
        self.assertEqual(self.login('a replacement password').status_code, 200)
        with self.assertRaises(ValueError):
            set_password(self.database, 'test-admin', 'another replacement', initialize=True)

    def test_csrf_including_login_and_all_mutation_verbs(self):
        for method in ('POST', 'PUT', 'PATCH', 'DELETE'):
            for headers in ({'X-CSRF-Token': ''}, {'X-CSRF-Token': 'wrong'},
                            {'Origin': ''}, {'Origin': 'https://evil.example'}, {'Sec-Fetch-Site': 'cross-site'}):
                self.call(method, '/products/unknown', 403, headers=headers)
        for headers in ({'Origin': ''}, {'Origin': 'https://evil.example'}, {'X-Veyra-Login': ''}):
            self.assertEqual(self.login(**headers).status_code, 403)
        self.call('GET', '/products', 200)

    def test_shared_rate_limit_parallel_restart_and_window(self):
        self.client.cookies.clear()
        with ThreadPoolExecutor(max_workers=8) as pool:
            codes = list(pool.map(lambda n: self.login('incorrect', **{'X-Forwarded-For': f'192.0.2.{n}'}).status_code, range(8)))
        self.assertEqual(codes.count(401), 5)
        self.assertEqual(codes.count(429), 3)
        with TestClient(create_app(self.database), base_url='https://testserver') as restarted:
            result = restarted.post('/auth/login', json={'username': 'test-admin', 'password': 'test password for admin'},
                                    headers={'Origin': 'https://testserver', 'X-Veyra-Login': '1'})
            self.assertEqual(result.status_code, 429)
            self.assertGreater(int(result.headers['Retry-After']), 0)
        with self.database.connect(write=True) as db:
            db.execute('UPDATE admin_login_limit SET reset_at = 0')
        self.assertEqual(self.login().status_code, 200)

    def test_uninitialized_and_missing_origin_fail_closed(self):
        with self.database.connect(write=True) as db:
            db.execute('DELETE FROM admin_sessions')
            db.execute('DELETE FROM admin_account')
        self.call('GET', '/spools', 401)
        self.assertEqual(self.login().status_code, 401)
        with patch.dict(os.environ, VEYRA_PUBLIC_ORIGIN=''):
            self.assertEqual(self.login().status_code, 503)
        set_password(self.database, 'test-admin', 'test password for admin', initialize=True)
        self.assertEqual(self.login().status_code, 200)

    def test_migration_preserves_inventory_and_device_keys(self):
        product = self.call('POST', '/products', 201, json={'brand': 'Manual', 'name': 'PLA'})['id']
        self.call('POST', '/spools', 201, json={'product_id': product, 'initial_weight_g': 1000})
        device = self.call('POST', '/settings/devices', 201, json={'name': 'Waveshare'})
        tables = ['spools', 'devices', 'device_keys', 'device_connections', 'device_pairings']
        with self.database.connect(write=True) as db:
            before = {name: db.all('SELECT * FROM ' + name) for name in tables}
            for name in ('admin_sessions', 'admin_account', 'admin_login_limit'):
                db.execute('DROP TABLE ' + name)
            db.execute("DELETE FROM schema_migrations WHERE version = '007_admin_auth'")
        self.database.migrate()
        with self.database.connect() as db:
            self.assertEqual(before, {name: db.all('SELECT * FROM ' + name) for name in tables})
        self.client.cookies.clear()
        # Existing credential still authenticates: unknown measurement, not unauthorized.
        self.call('GET', '/api/devices/v1/measurements/00000000-0000-0000-0000-000000000000', 404,
                  headers={'Authorization': 'Bearer ' + device['api_key']})
        self.call('GET', '/spools', 401)
