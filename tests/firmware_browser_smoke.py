"""Isolated browser → real FastAPI/SQLite OTA workflow; no live service or hardware."""
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from playwright.sync_api import expect, sync_playwright
from test_firmware_ota import FirmwareTest


def main():
    FirmwareTest.setUpClass()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=os.getenv('VEYRA_CHROMIUM_PATH'))
        for width in (390, 800, 1440):
            fixture = FirmwareTest()
            fixture.setUp()
            page = browser.new_page(viewport={'width': width, 'height': 900})
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            def route(request_route):
                request = request_route.request
                headers = dict(request.headers)
                if '/settings/firmware' in request.url:
                    headers.update(fixture.admin)  # Simulated authenticated proxy, not browser credentials.
                response = fixture.client.request(request.method, request.url,
                                                  headers=headers, content=request.post_data_buffer)
                request_route.fulfill(status=response.status_code, headers=dict(response.headers), body=response.content)
            page.route('https://testserver/**', route)
            try:
                page.goto('https://testserver/#einstellungen/geraete')
                panel = page.get_by_role('region', name='Firmwareverwaltung')
                expect(panel).to_contain_text('Installierte Version: 1')
                panel.get_by_label('Signiertes Firmwarepaket auswählen').set_input_files({
                    'name': 'test.veyra', 'mimeType': 'application/octet-stream', 'buffer': fixture.package()})
                panel.get_by_role('button', name='Firmware hochladen', exact=True).click()
                expect(panel).to_contain_text('Version 2 geprüft und gespeichert')
                panel.get_by_role('button', name='Firmware aktualisieren', exact=True).click()
                expect(panel).to_contain_text('Wartet auf die Waage')
                job = fixture.poll()['job']['id']
                fixture.report(job, 'downloading', 40)
                page.reload()
                expect(panel).to_contain_text('Wird geladen · 40 %')
                expect(panel.get_by_role('button', name='Firmware aktualisieren')).to_be_disabled()
                fixture.report(job, 'rebooting', 100)
                fixture.report(job, 'succeeded', 100, version=2)
                page.reload()
                expect(panel).to_contain_text('Erfolgreich installiert')
                expect(panel).to_contain_text('Installierte Version: 2')
                assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
                page.screenshot(path=f'/tmp/veyra-ota-{width}.png', full_page=True)
                # Explicitly verify the UI's disabled state on an unprotected deployment.
                os.environ['VEYRA_OTA_ENABLED'] = '0'
                page.reload()
                expect(panel).to_contain_text('OTA-Verwaltung gesperrt')
                expect(panel.get_by_role('button', name='Firmware hochladen')).to_be_disabled()
                assert not errors, errors
                print(f'OTA browser workflow and disabled state: {width}px OK')
            finally:
                page.close()
                fixture.doCleanups()
        browser.close()


if __name__ == '__main__':
    main()
