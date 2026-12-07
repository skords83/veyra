"""Real HTTPS login/logout, cookie enforcement and responsive layout."""
import os
from playwright.sync_api import expect, sync_playwright
from http_admin import login_page


def main():
    base = os.environ['VEYRA_BROWSER_URL']
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=os.getenv('VEYRA_CHROMIUM_PATH'))
        for width in (390, 800, 1440):
            page = browser.new_page(viewport={'width': width, 'height': 900}, ignore_https_errors=True)
            page.goto(base + '/')
            expect(page).to_have_url(base + '/login')
            assert page.request.get(base + '/spools').status == 401
            page.get_by_label('Benutzername').fill('ci-admin')
            page.get_by_label('Passwort', exact=True).fill('incorrect')
            page.get_by_role('button', name='Anmelden', exact=True).click()
            expect(page.get_by_role('status')).to_have_text('Anmeldung fehlgeschlagen.')
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            page.screenshot(path=f'/tmp/veyra-login-{width}.png', full_page=True)
            login_page(page, base)
            expect(page.get_by_role('heading', name='Meine Spulen')).to_be_visible()
            cookies = page.context.cookies()
            cookie = next(c for c in cookies if c['name'] == '__Host-veyra-session')
            assert cookie['secure'] and cookie['httpOnly'] and cookie['sameSite'] == 'Strict'
            assert cookie['value'] not in page.evaluate('document.cookie')
            assert page.evaluate('localStorage.length') == 0
            assert page.request.post(base + '/products', data={'brand': 'No', 'name': 'CSRF'},
                                     headers={'X-CSRF-Token': ''}).status == 403
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            page.get_by_role('button', name='Abmelden', exact=True).click()
            expect(page).to_have_url(base + '/login')
            assert page.request.get(base + '/spools').status == 401
            page.goto(base + '/')
            expect(page).to_have_url(base + '/login')
            page.close()
            print(f'HTTPS login/logout, cookie, CSRF, layout: {width}px OK')
        browser.close()


if __name__ == '__main__':
    main()
