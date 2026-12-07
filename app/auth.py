"""Single administrator, revocable database sessions; no proxy identity trust."""
import hashlib
import hmac
import os
import secrets
import time
from urllib.parse import urlsplit

from argon2 import PasswordHasher, Type
from argon2.exceptions import VerificationError, InvalidHashError
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

HASHER = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=1, type=Type.ID)
COOKIE = '__Host-veyra-session'
SESSION_SECONDS = 12 * 60 * 60
LOGIN_WINDOW = 15 * 60
LOGIN_ATTEMPTS = 5


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def csrf(token):
    return hmac.new(token.encode(), b'veyra-csrf-v1', hashlib.sha256).hexdigest()


def origin():
    value = os.getenv('VEYRA_PUBLIC_ORIGIN', '')
    parsed = urlsplit(value)
    if (parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password
            or parsed.path or parsed.query or parsed.fragment):
        raise HTTPException(503, 'Anmeldung nicht eingerichtet: HTTPS-Ursprung konfigurieren')
    return value


def check_origin(request):
    if (request.headers.get('origin') != origin()
            or request.headers.get('sec-fetch-site') == 'cross-site'):
        raise HTTPException(403, 'Fremder oder fehlender Ursprung')


def session(database, request):
    token = request.cookies.get(COOKIE, '')
    if not token or len(token) > 128:
        raise HTTPException(401, 'Anmeldung erforderlich')
    with database.connect() as db:
        account = db.one('SELECT a.username FROM admin_sessions s JOIN admin_account a ON a.id = s.account_id '
                         'WHERE s.token_hash = ? AND s.expires_at > ?', (digest(token), int(time.time())))
    if not account:
        raise HTTPException(401, 'Sitzung abgelaufen. Bitte erneut anmelden.')
    return account['username']


def authorize(database, request):
    # Default deny: only device protocols and inert public assets bypass sessions.
    path = request.url.path
    public = {'/login', '/health', '/auth/login', '/static/style.css', '/static/login.js', '/ofd-license'}
    if path in public or path.startswith('/api/devices/v1/') or path in {
            '/api/pairing/v1/requests', '/api/pairing/v1/claim'}:
        return
    if request.headers.get('authorization'):
        raise HTTPException(403, 'Geräteschlüssel erlauben keine Verwaltung')
    request.state.admin = session(database, request)
    if request.method not in {'GET', 'HEAD', 'OPTIONS'}:
        check_origin(request)
        if not hmac.compare_digest(request.headers.get('x-csrf-token', '').encode(), csrf(request.cookies[COOKIE]).encode()):
            raise HTTPException(403, 'Ungültiger CSRF-Schutz')


def install_auth(app, database):
    @app.middleware('http')
    async def guard(request, call_next):
        try:
            await run_in_threadpool(authorize, database, request)
            response = await call_next(request)
        except HTTPException as error:
            if error.status_code == 401 and request.url.path == '/':
                response = RedirectResponse('/login', status_code=303)
            else:
                response = JSONResponse({'detail': error.detail}, status_code=error.status_code)
        response.headers['Cache-Control'] = 'no-store'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Referrer-Policy'] = 'same-origin'
        response.headers['X-Frame-Options'] = 'DENY'
        return response

    router = APIRouter(prefix='/auth')

    class Login(BaseModel):
        username: str = Field(min_length=1, max_length=120)
        password: str = Field(min_length=1, max_length=1024)

    @router.post('/login')
    def login(data: Login, request: Request):
        check_origin(request)
        if request.headers.get('x-veyra-login') != '1' or request.headers.get('authorization'):
            raise HTTPException(403, 'Ungültige Anmeldeanfrage')
        now = int(time.time())
        # Shared across workers/restarts; fixed installation-wide budget prevents
        # bypass via spoofed forwarding headers or changing usernames/IPs.
        with database.connect(write=True) as db:
            limit = db.one('SELECT * FROM admin_login_limit WHERE id = 1')
            if limit['reset_at'] <= now:
                db.execute('UPDATE admin_login_limit SET attempts = 0, reset_at = ? WHERE id = 1', (now + LOGIN_WINDOW,))
            elif limit['attempts'] >= LOGIN_ATTEMPTS:
                return JSONResponse({'detail': 'Zu viele Anmeldeversuche. Bitte später erneut versuchen.'},
                                    status_code=429, headers={'Retry-After': str(limit['reset_at'] - now)})
            db.execute('UPDATE admin_login_limit SET attempts = attempts + 1 WHERE id = 1')
            account = db.one('SELECT * FROM admin_account WHERE id = 1')
            valid = False
            if account:
                try:
                    valid = HASHER.verify(account['password_hash'], data.password)
                except (VerificationError, InvalidHashError):
                    pass
            if not valid or not hmac.compare_digest(data.username.encode(), account['username'].encode() if account else b''):
                return JSONResponse({'detail': 'Anmeldung fehlgeschlagen.'}, status_code=401)
            if HASHER.check_needs_rehash(account['password_hash']):
                db.execute('UPDATE admin_account SET password_hash = ? WHERE id = 1', (HASHER.hash(data.password),))
            db.execute('UPDATE admin_login_limit SET attempts = 0, reset_at = 0 WHERE id = 1')
            db.execute('DELETE FROM admin_sessions WHERE expires_at <= ? OR token_hash = ?',
                       (now, digest(request.cookies.get(COOKIE, ''))))
            token = secrets.token_urlsafe(32)
            db.execute('INSERT INTO admin_sessions VALUES (?, 1, ?)', (digest(token), now + SESSION_SECONDS))
        response = JSONResponse({'username': account['username'], 'csrf_token': csrf(token)})
        response.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, secure=True, httponly=True, samesite='strict', path='/')
        return response

    @router.get('/session')
    def current(request: Request):
        return {'username': request.state.admin, 'csrf_token': csrf(request.cookies[COOKIE])}

    @router.post('/logout')
    def logout(request: Request):
        with database.connect(write=True) as db:
            db.execute('DELETE FROM admin_sessions WHERE token_hash = ?', (digest(request.cookies[COOKIE]),))
        response = JSONResponse({'status': 'ok'})
        response.delete_cookie(COOKIE, secure=True, httponly=True, samesite='strict', path='/')
        return response

    app.include_router(router)


def set_password(database, username, password, *, initialize=False):
    if not 1 <= len(username) <= 120 or username != username.strip() or not username.isprintable():
        raise ValueError('Benutzername muss 1–120 druckbare Zeichen enthalten, ohne äußere Leerzeichen')
    if not 15 <= len(password) <= 1024:
        raise ValueError('Passwort muss 15–1024 Zeichen enthalten')
    encoded = HASHER.hash(password)
    with database.connect(write=True) as db:
        exists = db.one('SELECT id FROM admin_account WHERE id = 1')
        if initialize and exists:
            raise ValueError('Administratorkonto existiert bereits; reset verwenden')
        if not initialize and not exists:
            raise ValueError('Noch kein Administratorkonto; init verwenden')
        db.execute('INSERT INTO admin_account VALUES (1, ?, ?) ON CONFLICT(id) DO UPDATE '
                   'SET username = excluded.username, password_hash = excluded.password_hash', (username, encoded))
        db.execute('DELETE FROM admin_sessions')
        db.execute('UPDATE admin_login_limit SET attempts = 0, reset_at = 0 WHERE id = 1')
