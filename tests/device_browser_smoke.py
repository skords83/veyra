"""Device settings against an isolated running test instance; no hardware needed."""
import os

from http_admin import login_page

from playwright.sync_api import expect, sync_playwright


def check(browser, base_url, width):
    page = browser.new_page(ignore_https_errors=True, viewport={'width': width, 'height': 844}, base_url=base_url)
    login_page(page, base_url)
    page.goto('/#einstellungen')
    page.get_by_role('link', name='Geräte', exact=True).click()
    expect(page.get_by_role('heading', name='Geräte', exact=True)).to_be_visible()
    expect(page.get_by_role('link', name='Einstellungen', exact=True)).to_have_attribute('aria-current', 'page')
    page.get_by_role('button', name='＋ Filamentwaage', exact=True).click()
    form = page.locator('#device-dialog')
    name = f'Browserwaage {width}'
    form.get_by_label('Gerätename').fill(name)
    page.evaluate("""() => {
      const original = window.fetch;
      window.registrations = 0;
      window.gate = new Promise(resolve => { window.release = resolve; });
      window.fetch = async (path, options) => {
        if (path === '/settings/devices' && options?.method === 'POST') {
          window.registrations++;
          await window.gate;
        }
        return original(path, options);
      };
    }""")
    form.get_by_role('button', name='Registrieren', exact=True).click()
    expect(form.get_by_role('button', name='Registrieren', exact=True)).to_be_disabled()
    page.locator('#device-form').evaluate('form => form.requestSubmit()')
    page.keyboard.press('Escape')
    expect(form).to_be_visible()
    assert page.evaluate('window.registrations') == 1
    page.evaluate('window.release()')
    key_dialog = page.locator('#device-key-dialog')
    expect(key_dialog).to_be_visible()
    secret = key_dialog.get_by_label('API-Schlüssel').input_value()
    assert len(secret) >= 43
    assert key_dialog.evaluate('node => node.scrollWidth <= node.clientWidth')
    page.keyboard.press('Escape')
    expect(page.locator('#device-key')).to_have_value('')
    assert secret not in page.content()
    item = page.locator('#devices-list article').filter(has_text=name)
    expect(item).to_contain_text('Veyra-Geräte-API · Freigegeben')
    item.get_by_role('button', name='Umbenennen').click()
    renamed = name + ' <b>Nord</b>'
    form.get_by_label('Gerätename').fill(renamed)
    form.get_by_role('button', name='Speichern', exact=True).click()
    expect(form).not_to_be_visible()
    expect(item.get_by_role('heading')).to_have_text(renamed)
    expect(item.locator('b')).to_have_count(0)
    page.reload()
    expect(item).to_be_visible()
    expect(page.locator('#device-key')).to_have_value('')
    item.get_by_role('button', name='Widerrufen', exact=True).click()
    revoke = page.locator('#device-revoke-dialog')
    revoke.get_by_role('button', name='Abbrechen').click()
    expect(item).to_contain_text('Freigegeben')
    item.get_by_role('button', name='Widerrufen', exact=True).click()
    revoke.get_by_role('button', name='Widerrufen', exact=True).click()
    expect(revoke).not_to_be_visible()
    expect(item).to_contain_text('Widerrufen')
    expect(item.get_by_role('button', name='Widerrufen')).to_have_count(0)
    assert page.request.post('/api/devices/v1/nfc/lookup', data={'uid': 'AABB'},
                             headers={'Authorization': f'Bearer {secret}'}).status == 401
    assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
    page.get_by_role('link', name='Filamentmarken', exact=True).click()
    expect(page.get_by_role('heading', name='Meine Filamentmarken')).to_be_visible()
    page.go_back()
    expect(item).to_be_visible()
    page.screenshot(path=f'/tmp/veyra-devices-{width}.png', full_page=True)
    page.close()


def main():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=os.getenv('VEYRA_CHROMIUM_PATH'))
        for width in (390, 800, 1440):
            check(browser, os.getenv('VEYRA_BROWSER_URL', 'http://127.0.0.1:8787'), width)
        browser.close()


if __name__ == '__main__':
    main()
