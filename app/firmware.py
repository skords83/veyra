"""Fail-closed OTA administration and device-scoped delivery."""
import hmac
import os
import time
from pathlib import Path
from typing import Literal
from uuid import UUID

from cryptography.exceptions import InvalidSignature
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import Field

from .db import new_id, timestamp
from .device_management import browser_only
from .devices import Credentials, authenticate
from .firmware_package import HARDWARE, MAX_PACKAGE, parse_manifest, unpack_package
from .spools import Input

ACTIVE = ('queued', 'downloading', 'rebooting')


def admin(request: Request, response: Response):
    browser_only(request, response)
    token = os.getenv('VEYRA_OTA_PROXY_TOKEN', '')
    origin = os.getenv('VEYRA_OTA_ADMIN_ORIGIN', '')
    if (os.getenv('VEYRA_OTA_ENABLED') != '1' or len(token) < 32 or
            not origin.startswith('https://') or not os.getenv('VEYRA_OTA_PUBLIC_KEY_FILE')):
        raise HTTPException(503, 'OTA-Verwaltung gesperrt: Proxy-Schutz und Prüfschlüssel konfigurieren')
    if not hmac.compare_digest(request.headers.get('x-veyra-ota-admin', ''), token):
        raise HTTPException(403, 'Geschützter administrativer Zugang erforderlich')
    if request.method != 'GET' and request.headers.get('origin') != origin:
        raise HTTPException(403, 'Administrativer Ursprung fehlt oder stimmt nicht')
    actor = request.headers.get('x-veyra-ota-user', '')
    if not actor or len(actor) > 120 or not actor.isprintable():
        raise HTTPException(403, 'Authentifizierte Proxy-Identität fehlt')
    return actor


def identity(db, credentials):
    key_id = authenticate(db, credentials)
    return db.one('SELECT c.device_id FROM device_keys k JOIN device_connections c '
                  'ON c.id = k.connection_id WHERE k.id = ?', (key_id,))['device_id']


def expire(db):
    db.execute("UPDATE firmware_jobs SET status = 'expired', updated_at = ? "
               "WHERE status IN ('queued','downloading','rebooting') AND expires_at <= ?",
               (timestamp(), int(time.time())))


def job_for(db, job_id, device_id):
    job = db.one('SELECT * FROM firmware_jobs WHERE id = ? AND device_id = ?', (str(job_id), device_id))
    if not job:
        raise HTTPException(404, 'Updateauftrag nicht gefunden')
    return job


class Report(Input):
    version: int = Field(strict=True, ge=1, le=2147483647)
    hardware: Literal[HARDWARE]


class Approval(Input):
    release_id: UUID


class Progress(Input):
    status: Literal['downloading', 'rebooting', 'succeeded', 'failed']
    progress: int = Field(strict=True, ge=0, le=100)
    error: Literal['', 'download', 'manifest', 'signature', 'image', 'storage', 'boot', 'interrupted'] = ''
    version: int = Field(strict=True, ge=1, le=2147483647)


def firmware_routers(database):
    management = APIRouter(prefix='/settings/firmware', dependencies=[Depends(admin)])
    device = APIRouter(prefix='/api/devices/v1/firmware')

    @management.get('')
    def overview():
        with database.connect(write=True) as db:
            expire(db)
            releases = db.all('SELECT id, version, hardware, created_at, manifest FROM firmware_releases ORDER BY version DESC')
            for release in releases:
                release['expires_at'] = int(release.pop('manifest').split('\n')[5])
            return {'releases': releases, 'devices': db.all('SELECT * FROM device_firmware'),
                    'jobs': db.all('SELECT * FROM firmware_jobs ORDER BY created_at DESC LIMIT 200')}

    @management.post('/releases', status_code=201)
    async def upload(request: Request, actor=Depends(admin)):
        package = bytearray()
        async for chunk in request.stream():
            if len(package) + len(chunk) > MAX_PACKAGE:
                raise HTTPException(413, 'Firmwarepaket zu groß')
            package.extend(chunk)
        try:
            key = Path(os.environ['VEYRA_OTA_PUBLIC_KEY_FILE']).read_bytes()
            header, metadata, image = unpack_package(bytes(package), key)
        except OSError as error:
            raise HTTPException(503, 'Prüfschlüssel nicht verfügbar') from error
        except (ValueError, TypeError, KeyError, AttributeError, UnicodeError, InvalidSignature) as error:
            raise HTTPException(422, 'Firmwarepaket ungültig, abgelaufen oder Signatur nicht vertrauenswürdig') from error
        with database.connect(write=True) as db:
            if db.one('SELECT id FROM firmware_releases WHERE version = ?', (metadata['version'],)):
                raise HTTPException(409, 'Firmwareversion bereits vorhanden; neue Versionsnummer verwenden')
            release_id = new_id()
            db.execute('INSERT INTO firmware_releases VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                       (release_id, metadata['version'], metadata['hardware'], header['manifest'],
                        header['signature'], image, timestamp(), actor))
            return {'id': release_id, **metadata}

    @management.post('/devices/{device_id}/jobs', status_code=201)
    def approve(device_id: UUID, data: Approval, actor=Depends(admin)):
        with database.connect(write=True) as db:
            expire(db)
            identity_ = str(device_id)
            target = db.one("SELECT f.* FROM device_firmware f JOIN devices d ON d.id = f.device_id "
                            "WHERE d.id = ? AND d.revoked_at IS NULL", (identity_,))
            release = db.one('SELECT * FROM firmware_releases WHERE id = ?', (str(data.release_id),))
            if not target or not release:
                raise HTTPException(409, 'OTA-Basisgerät oder Firmware fehlt')
            try:
                metadata = parse_manifest(release['manifest'])
            except ValueError as error:
                raise HTTPException(409, 'Firmwarepaket abgelaufen') from error
            if target['hardware'] != release['hardware'] or target['version'] >= release['version']:
                raise HTTPException(409, 'Hardware oder Firmwareversion passt nicht')
            if db.one("SELECT id FROM firmware_jobs WHERE device_id = ? AND status IN ('queued','downloading','rebooting')", (identity_,)):
                raise HTTPException(409, 'Für dieses Gerät läuft bereits ein Update')
            job_id, now = new_id(), timestamp()
            db.execute("INSERT INTO firmware_jobs VALUES (?, ?, ?, 'queued', 0, '', ?, ?, ?, ?)",
                       (job_id, identity_, release['id'], now, now, min(metadata['expires'], int(time.time()) + 3600), actor))
            return job_for(db, job_id, identity_)

    @management.post('/jobs/{job_id}/cancel')
    def cancel(job_id: UUID):
        with database.connect(write=True) as db:
            result = db.execute("UPDATE firmware_jobs SET status = 'cancelled', updated_at = ? WHERE id = ? AND status = 'queued'",
                                (timestamp(), str(job_id)))
            if not result.rowcount:
                raise HTTPException(409, 'Nur wartende Updates können abgebrochen werden')
        return {'status': 'cancelled'}

    @device.post('/poll')
    def poll(data: Report, credentials: Credentials, response: Response):
        response.headers['Cache-Control'] = 'no-store'
        with database.connect(write=True) as db:
            device_id = identity(db, credentials)
            expire(db)
            db.execute('INSERT INTO device_firmware VALUES (?, ?, ?, ?) ON CONFLICT(device_id) DO UPDATE '
                       'SET version = excluded.version, hardware = excluded.hardware, seen_at = excluded.seen_at',
                       (device_id, data.version, data.hardware, timestamp()))
            job = db.one("SELECT j.*, r.manifest, r.signature FROM firmware_jobs j JOIN firmware_releases r ON r.id = j.release_id "
                         "WHERE j.device_id = ? AND j.status IN ('queued','downloading','rebooting')", (device_id,))
            if not job:
                return {'job': None}
            return {'job': {k: job[k] for k in ('id', 'status', 'manifest', 'signature', 'expires_at')}}

    @device.get('/jobs/{job_id}/image')
    def download(job_id: UUID, credentials: Credentials):
        with database.connect(write=True) as db:
            device_id = identity(db, credentials)
            expire(db)
            job = job_for(db, job_id, device_id)
            if job['status'] != 'downloading':
                raise HTTPException(409, 'Update nicht zum Download freigegeben')
            release = db.one('SELECT image FROM firmware_releases WHERE id = ?', (job['release_id'],))
            return Response(bytes(release['image']), media_type='application/octet-stream', headers={'Cache-Control': 'no-store'})

    @device.post('/jobs/{job_id}/status')
    def progress(job_id: UUID, data: Progress, credentials: Credentials):
        with database.connect(write=True) as db:
            device_id = identity(db, credentials)
            expire(db)
            job = job_for(db, job_id, device_id)
            transitions = {'queued': ('downloading', 'failed'), 'downloading': ('downloading', 'rebooting', 'failed'),
                           'rebooting': ('succeeded', 'failed')}
            if job['status'] == data.status and job['status'] in ('succeeded', 'failed'):
                return job
            if data.status not in transitions.get(job['status'], ()) or data.progress < job['progress']:
                raise HTTPException(409, 'Ungültiger Updatezustand oder Fortschritt')
            version = db.one('SELECT version FROM firmware_releases WHERE id = ?', (job['release_id'],))['version']
            if data.status == 'succeeded' and (data.version != version or data.progress != 100):
                raise HTTPException(409, 'Installierte Version stimmt nicht')
            if data.status == 'rebooting' and data.progress != 100:
                raise HTTPException(409, 'Download noch nicht vollständig')
            if (data.status == 'failed') != bool(data.error):
                raise HTTPException(422, 'Fehlercode passt nicht zum Status')
            db.execute('UPDATE firmware_jobs SET status = ?, progress = ?, error = ?, updated_at = ? WHERE id = ?',
                       (data.status, data.progress, data.error, timestamp(), job['id']))
            if data.status == 'succeeded':
                db.execute('UPDATE device_firmware SET version = ?, seen_at = ? WHERE device_id = ?',
                           (data.version, timestamp(), device_id))
            return job_for(db, job_id, device_id)

    return management, device
