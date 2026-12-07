"""Authenticated clients for disposable test stacks; credentials supplied by CI."""
import json
import os
import ssl
from http.cookiejar import CookieJar
from urllib.request import HTTPCookieProcessor, HTTPSHandler, Request, build_opener

_opener = None
_csrf = None


def urlopen(request, timeout=10):
    global _opener, _csrf
    base = os.environ['VEYRA_BROWSER_URL']
    if _opener is None:
        _opener = build_opener(HTTPCookieProcessor(CookieJar()),
                               HTTPSHandler(context=ssl.create_default_context(cafile=os.getenv('VEYRA_TEST_CA'))))
        body = json.dumps({'username': 'ci-admin', 'password': os.environ['VEYRA_TEST_ADMIN_PASSWORD']}).encode()
        with _opener.open(Request(base + '/auth/login', data=body, headers={
                'Origin': base, 'X-Veyra-Login': '1', 'Content-Type': 'application/json'})) as response:
            _csrf = json.load(response)['csrf_token']
    if isinstance(request, str):
        request = Request(request.replace('http://127.0.0.1:8787', base))
    else:
        request.full_url = request.full_url.replace('http://127.0.0.1:8787', base)
    request.add_header('Origin', base)
    request.add_header('X-CSRF-Token', _csrf)
    return _opener.open(request, timeout=timeout)


def login_page(page, base, username='ci-admin', password=None):
    page.goto(base + '/login')
    page.get_by_label('Benutzername').fill(username)
    page.get_by_label('Passwort', exact=True).fill(password or os.environ['VEYRA_TEST_ADMIN_PASSWORD'])
    page.get_by_role('button', name='Anmelden', exact=True).click()
    page.wait_for_url(base + '/')
    session = page.request.get(base + '/auth/session').json()
    # Also supports explicit page.request mutations in browser regression tests.
    page.context.set_extra_http_headers({'Origin': base, 'X-CSRF-Token': session['csrf_token']})
