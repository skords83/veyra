"""Short-lived device grants. Administration stays inside the trusted browser surface."""
import os
import secrets
import time

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import Field

from .device_management import DeviceName, browser_only
from .device_keys import provision
from .devices import key_hash

TTL = 300


class Approval(DeviceName):
    code: str = Field(pattern=r"^[A-Z2-9]{8}$")


def pairing_routers(database):
    def enabled():
        # Enabling explicitly acknowledges that /settings remains protected by
        # the deployment. Origin checks alone are not administrator authentication.
        if os.getenv("VEYRA_PAIRING_ENABLED") != "1":
            raise HTTPException(503, "Kopplung ist für diese Installation nicht freigeschaltet")

    def transport(request: Request):
        enabled()
        if request.url.scheme != "https":
            raise HTTPException(400, "Kopplung erfordert HTTPS")

    public = APIRouter(prefix="/api/pairing/v1", dependencies=[Depends(transport)])
    admin = APIRouter(prefix="/settings/pairing", dependencies=[Depends(enabled), Depends(browser_only)])

    @public.post("/requests", status_code=201)
    def start():
        now = int(time.time())
        with database.connect(write=True) as db:
            db.execute("DELETE FROM device_pairings WHERE expires_at <= ?", (now,))
            recent = db.one("SELECT COUNT(*) AS n FROM device_pairings WHERE created_at > ?", (now - 60,))["n"]
            count = db.one("SELECT COUNT(*) AS n FROM device_pairings")["n"]
            if recent >= 12 or count >= 32:
                raise HTTPException(429, "Zu viele Kopplungsanfragen; später erneut versuchen")
            token = secrets.token_urlsafe(32)
            alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
            while True:
                code = ''.join(secrets.choice(alphabet) for _ in range(8))
                if not db.one("SELECT code FROM device_pairings WHERE code = ?", (code,)):
                    break
            db.execute("INSERT INTO device_pairings (code, secret_hash, created_at, expires_at) VALUES (?, ?, ?, ?)",
                       (code, key_hash(token), now, now + TTL))
        return JSONResponse({"code": code, "token": token, "expires_in": TTL, "interval": 5},
                            status_code=201, headers={"Cache-Control": "no-store"})

    @admin.post("/approve")
    def approve(data: Approval):
        with database.connect(write=True) as db:
            changed = db.execute("UPDATE device_pairings SET approved_name = ? WHERE code = ? "
                                 "AND expires_at > ? AND approved_name IS NULL AND consumed_at IS NULL",
                                 (data.name, data.code, int(time.time()))).rowcount
            if not changed:
                raise HTTPException(409, "Code ungültig, abgelaufen oder bereits bestätigt")
        return {"status": "approved"}

    @public.post("/claim")
    def claim(request: Request):
        auth = request.headers.get("authorization", "")
        if not auth.startswith("Bearer ") or len(auth) != 50:
            raise HTTPException(401, "Ungültige Kopplungsberechtigung")
        with database.connect(write=True) as db:
            row = db.one("SELECT * FROM device_pairings WHERE secret_hash = ?", (key_hash(auth[7:]),))
            if not row:
                raise HTTPException(401, "Ungültige Kopplungsberechtigung")
            if row["expires_at"] <= int(time.time()) or row["consumed_at"] is not None:
                raise HTTPException(410, "Kopplungsanfrage abgelaufen oder verbraucht")
            if row["approved_name"] is None:
                return JSONResponse({"status": "pending"}, status_code=202, headers={"Cache-Control": "no-store"})
            device_id, secret = provision(db, row["approved_name"])
            db.execute("UPDATE device_pairings SET consumed_at = ? WHERE code = ?", (int(time.time()), row["code"]))
        # No permanent plaintext key in the database, approval response or QR URL.
        return JSONResponse({"device_id": device_id, "api_key": secret}, headers={"Cache-Control": "no-store"})

    return public, admin
