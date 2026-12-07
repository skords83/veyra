"""Isolated HTTPS pairing, real browser confirmation and simulated device retrieval."""
import os
import socket
import ssl
import subprocess
import tempfile
import time
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.auth import set_password
from app.db import Database
import httpx
from playwright.sync_api import expect, sync_playwright


def main():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        cert, key = root / 'cert.pem', root / 'key.pem'
        subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '1',
                        '-subj', '/CN=localhost', '-addext', 'subjectAltName=DNS:localhost',
                        '-keyout', str(key), '-out', str(cert)], check=True, capture_output=True)
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        base = f'https://localhost:{port}'
        database = Database(root / 'test.sqlite')
        database.migrate()
        set_password(database, 'test-admin', 'isolated pairing password', initialize=True)
        env = {**os.environ, 'VEYRA_PUBLIC_ORIGIN': base, 'VEYRA_SQLITE_PATH': str(root / 'test.sqlite'), 'VEYRA_PAIRING_ENABLED': '1'}
        import sys
        process = subprocess.Popen([sys.executable, '-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1',
                                    '--port', str(port), '--ssl-certfile', str(cert), '--ssl-keyfile', str(key)],
                                   env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        base = f'https://localhost:{port}'
        try:
            context = ssl.create_default_context(cafile=str(cert))
            with httpx.Client(base_url=base, verify=context, trust_env=False) as device:
                for _ in range(100):
                    try:
                        if device.get('/health').status_code == 200:
                            break
                    except httpx.ConnectError:
                        pass
                    time.sleep(.1)
                else:
                    raise AssertionError('Local HTTPS fixture did not start')
                try:
                    httpx.get(base + '/health', trust_env=False)
                    raise AssertionError('Untrusted test CA was accepted')
                except httpx.ConnectError:
                    pass
                with sync_playwright() as playwright:
                    browser = playwright.chromium.launch(executable_path=os.getenv('VEYRA_CHROMIUM_PATH'))
                    for width in (390, 800, 1440):
                        # Only the browser fixture bypasses trust for its temporary CA.
                        page = browser.new_page(viewport={'width': width, 'height': 844}, ignore_https_errors=True)
                        grant = device.post('/api/pairing/v1/requests').json()
                        auth = {'Authorization': 'Bearer ' + grant['token']}
                        assert device.post('/api/pairing/v1/claim', headers=auth).status_code == 202
                        page.goto(base + '/#einstellungen/geraete/koppeln/' + grant['code'])
                        expect(page.get_by_role('button', name='Anmelden', exact=True)).to_be_visible()
                        page.get_by_label('Benutzername').fill('test-admin')
                        page.get_by_label('Passwort', exact=True).fill('isolated pairing password')
                        page.get_by_role('button', name='Anmelden', exact=True).click()
                        form = page.locator('#pair-dialog')
                        expect(form).to_be_visible()
                        expect(form.get_by_label('Kopplungscode')).to_have_value(grant['code'])
                        assert device.get('/settings/devices').status_code == 401
                        form.get_by_label('Gerätename').fill(f'Kopplungswaage {width}')
                        assert form.evaluate('node => node.scrollWidth <= node.clientWidth')
                        page.screenshot(path=f'/tmp/veyra-pairing-{width}.png')
                        form.get_by_role('button', name='Gerät verbindlich koppeln').click()
                        expect(form).not_to_be_visible()
                        result = device.post('/api/pairing/v1/claim', headers=auth)
                        assert result.status_code == 200, result.text
                        secret = result.json()['api_key']
                        assert secret not in page.content() and grant['token'] not in page.content()
                        assert secret not in page.url and grant['token'] not in page.url
                        probe = device.get('/api/devices/v1/measurements/00000000-0000-0000-0000-000000000000',
                                           headers={'Authorization': 'Bearer ' + secret})
                        assert probe.status_code == 404 and probe.json() == {'detail': 'Messung nicht gefunden'}
                        assert device.post('/api/pairing/v1/claim', headers=auth).status_code == 410
                        page.get_by_role('button', name='Geräte laden', exact=True).click()
                        expect(page.locator('#devices-list')).to_contain_text(f'Kopplungswaage {width}')
                        page.get_by_role('button', name='Mit Code koppeln').click()
                        form.get_by_label('Kopplungscode').fill(grant['code'])
                        form.get_by_label('Gerätename').fill('Wiederholung')
                        form.get_by_role('button', name='Gerät verbindlich koppeln').click()
                        expect(form.locator('.status')).to_contain_text('bereits bestätigt')
                        expect(form).to_be_visible()
                        page.close()
                    browser.close()
                print('HTTPS pairing, certificate rejection, browser confirmation (390/800/1440), device probe and replay rejection passed')
        finally:
            process.terminate()
            process.wait(timeout=10)


if __name__ == '__main__':
    main()
