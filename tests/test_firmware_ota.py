import hashlib
import json
import os
import struct
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from app.firmware_package import HARDWARE, MAX_PACKAGE, SLOT_SIZE, unpack_package
from test_inventory import InventoryFixture

ADMIN = '/settings/firmware'
API = '/api/devices/v1/firmware'


def test_image(version=2):
    """Structurally valid synthetic ESP-S3 application, never for hardware use."""
    payload = b'\x32\x54\xcd\xab' + b'\0' * 252
    payload += f'VEYRA_OTA_ID:{HARDWARE}:{version}:\0'.encode()
    image = bytearray(24)
    image[0:2] = bytes([0xE9, 1])
    image[12] = 9
    image[23] = 1
    image.extend(struct.pack('<II', 0x3c000020, len(payload)) + payload)
    checksum = 0xEF
    for value in payload:
        checksum ^= value
    image.extend(b'\0' * (15 - len(image) % 16) + bytes([checksum]))
    image.extend(hashlib.sha256(image).digest())
    return bytes(image)


class FirmwareTest(InventoryFixture):
    @classmethod
    def setUpClass(cls):
        cls.key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
        cls.public = cls.key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)

    def setUp(self):
        super().setUp()
        self.client.base_url = 'https://testserver'
        keyfile = self.root / 'public.pem'
        keyfile.write_bytes(self.public)
        env = patch.dict(os.environ, VEYRA_OTA_ENABLED='1', VEYRA_OTA_PROXY_TOKEN='a' * 48,
                         VEYRA_OTA_ADMIN_ORIGIN='https://testserver', VEYRA_OTA_PUBLIC_KEY_FILE=str(keyfile))
        env.start()
        self.addCleanup(env.stop)
        self.admin = {'X-Veyra-Ota-Admin': 'a' * 48, 'X-Veyra-Ota-User': 'test-admin', 'Origin': 'https://testserver'}
        result = self.call('POST', '/settings/devices', 201, json={'name': 'Scale'})
        self.device = result['device']['id']
        self.auth = {'Authorization': 'Bearer ' + result['api_key']}
        self.poll()

    def poll(self, version=1, auth=None):
        return self.call('POST', API + '/poll', 200, headers=auth or self.auth,
                         json={'version': version, 'hardware': HARDWARE})

    def package(self, version=2, image=None, changes=None, key=None):
        image = test_image(version) if image is None else image
        fields = ['veyra-ota-v1', HARDWARE, str(version), str(len(image)), hashlib.sha256(image).hexdigest(), str(int(time.time()) + 3600), '']
        for index, value in (changes or {}).items():
            fields[index] = value
        manifest = '\n'.join(fields)
        signature = (key or self.key).sign(manifest.encode(), padding.PKCS1v15(), hashes.SHA256()).hex()
        header = json.dumps(dict(manifest=manifest, signature=signature)).encode()
        return len(header).to_bytes(4, 'big') + header + image

    def upload(self, package=None, expected=201):
        return self.call('POST', ADMIN + '/releases', expected, headers=self.admin, content=self.package() if package is None else package)

    def approve(self, release=None, expected=201):
        release = release or self.upload()['id']
        return self.call('POST', ADMIN + f'/devices/{self.device}/jobs', expected, headers=self.admin, json={'release_id': release})

    def report(self, job, status, progress=0, version=1, error='', expected=200, auth=None):
        return self.call('POST', API + f'/jobs/{job}/status', expected, headers=auth or self.auth,
                         json=dict(status=status, progress=progress, version=version, error=error))

    def test_complete_flow_and_config_preserved(self):
        with self.database.connect() as db:
            before = db.all('SELECT * FROM device_keys')
        job = self.approve()['id']
        polled = self.poll()['job']
        self.assertEqual(polled['id'], job)
        self.report(job, 'downloading')
        self.report(job, 'downloading', 30)
        download = self.client.get(API + f'/jobs/{job}/image', headers=self.auth)
        self.assertEqual(download.status_code, 200)
        self.assertEqual(download.content, test_image())
        self.assertEqual(download.headers['cache-control'], 'no-store')
        self.report(job, 'rebooting', 100)
        self.report(job, 'succeeded', 100, version=2)
        self.report(job, 'succeeded', 100, version=2)  # Lost response is retryable.
        self.assertIsNone(self.poll(2)['job'])
        overview = self.call('GET', ADMIN, 200, headers=self.admin)
        self.assertEqual(overview['devices'][0]['version'], 2)
        self.assertEqual(overview['jobs'][0]['approved_by'], 'test-admin')
        with self.database.connect() as db:
            self.assertEqual(db.all('SELECT * FROM device_keys'), before)

    def test_admin_closed_without_proxy_and_no_device_escalation(self):
        for headers in ({}, self.auth, {'X-Veyra-Ota-Admin': 'wrong'},
                        {**self.admin, 'Authorization': self.auth['Authorization']},
                        {**self.admin, 'Origin': 'https://evil.example'},
                        {**self.admin, 'Sec-Fetch-Site': 'cross-site'},
                        {**self.admin, 'X-Veyra-Ota-User': ''}):
            self.call('POST', ADMIN + '/releases', 403, headers=headers, content=self.package())
        for name, value in [('VEYRA_OTA_ENABLED', '0'), ('VEYRA_OTA_PROXY_TOKEN', 'short'),
                            ('VEYRA_OTA_ADMIN_ORIGIN', ''), ('VEYRA_OTA_PUBLIC_KEY_FILE', '')]:
            with patch.dict(os.environ, {name: value}):
                self.call('GET', ADMIN, 503, headers=self.admin)
        self.call('POST', ADMIN + '/releases', 403, headers={k: v for k, v in self.admin.items() if k != 'Origin'}, content=self.package())
        self.call('GET', ADMIN, 403)
        self.call('POST', API + '/poll', 401, json={'version': 1, 'hardware': HARDWARE})

    def test_invalid_images_signatures_manifests_and_truncation(self):
        wrong_key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
        bad = [b'', b'\xff' * 40, self.package()[:-1], self.package() + b'X',
               self.package(image=b'not an image' * 32), self.package(key=wrong_key),
               self.package(changes={1: 'different-board'}), self.package(changes={2: '02'}),
               self.package(changes={5: str(int(time.time()) - 1)}),
               self.package(changes={3: str(SLOT_SIZE + 1)}), self.package(changes={4: 'a' * 64}),
               self.package(image=test_image(3))]
        for package in bad:
            with self.subTest(length=len(package)):
                self.upload(package, 422)
        self.upload(b'x' * (MAX_PACKAGE + 1), 413)
        self.assertEqual(self.call('GET', ADMIN, 200, headers=self.admin)['releases'], [])

    def test_versions_duplicate_and_one_active_job(self):
        release = self.upload()['id']
        self.upload(expected=409)
        job = self.approve(release)['id']
        self.approve(release, 409)
        self.call('POST', ADMIN + f'/jobs/{job}/cancel', 200, headers=self.admin)
        self.assertIsNone(self.poll()['job'])
        self.poll(2)
        self.approve(release, 409)
        older = self.upload(self.package(1))['id']
        self.approve(older, 409)

    def test_scoped_delivery_revocation_and_transitions(self):
        other = self.call('POST', '/settings/devices', 201, json={'name': 'Other'})
        auth = {'Authorization': 'Bearer ' + other['api_key']}
        job = self.approve()['id']
        self.assertIsNone(self.poll(auth=auth)['job'])
        self.call('GET', API + f'/jobs/{job}/image', 404, headers=auth)
        self.report(job, 'downloading', expected=404, auth=auth)
        self.call('GET', API + f'/jobs/{job}/image', 409, headers=self.auth)
        self.report(job, 'succeeded', 100, 2, expected=409)
        self.report(job, 'downloading', 40)
        self.report(job, 'downloading', 20, expected=409)
        self.report(job, 'rebooting', 90, expected=409)
        self.report(job, 'rebooting', 100)
        self.report(job, 'succeeded', 100, 1, expected=409)
        self.report(job, 'failed', 100, error='boot')
        self.report(job, 'downloading', 100, expected=409)
        self.call('POST', f'/settings/devices/{self.device}/revoke', 200)
        self.call('POST', API + '/poll', 401, headers=self.auth, json={'version': 1, 'hardware': HARDWARE})
        self.call('GET', API + f'/jobs/{job}/image', 401, headers=self.auth)

    def test_interrupted_download_expiry_and_retry(self):
        release = self.upload()['id']
        job = self.approve(release)['id']
        self.report(job, 'downloading', 20)
        # Reboot sees an unfinished job and reports interrupted; never claims success.
        self.assertEqual(self.poll()['job']['status'], 'downloading')
        self.report(job, 'failed', 100, error='interrupted')
        next_job = self.approve(release)['id']
        with self.database.connect(write=True) as db:
            db.execute('UPDATE firmware_jobs SET expires_at = 1 WHERE id = ?', (next_job,))
        self.assertIsNone(self.poll()['job'])
        self.call('GET', API + f'/jobs/{next_job}/image', 409, headers=self.auth)
        self.report(next_job, 'downloading', expected=409)
        self.approve(release)

    def test_concurrent_approval_is_serialized(self):
        release = self.upload()['id']
        def approve(_):
            return self.client.post(ADMIN + f'/devices/{self.device}/jobs', headers=self.admin, json={'release_id': release}).status_code
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(approve, range(2))), [201, 409])

    def test_partition_map_preserves_nvs_and_fits_flash(self):
        rows = [line.split(',') for line in Path('firmware/partitions_ota.csv').read_text().splitlines() if line and not line.startswith('#')]
        ranges = {row[0].strip(): (int(row[3].strip(), 16), int(row[4].strip(), 16)) for row in rows}
        self.assertEqual(ranges['nvs'], (0x9000, 0x5000))
        self.assertEqual(ranges['otadata'], (0xe000, 0x2000))
        self.assertEqual(ranges['ota_0'][1], SLOT_SIZE)
        self.assertEqual(ranges['ota_1'][1], SLOT_SIZE)
        ordered = sorted(ranges.values())
        for (start, size), (following, _) in zip(ordered, ordered[1:]):
            self.assertLessEqual(start + size, following)
        self.assertEqual(ordered[-1][0] + ordered[-1][1], 16 * 1024 * 1024)
