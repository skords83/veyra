"""Browser administration within the existing trusted local installation boundary."""
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import Field

from .device_keys import provision, revoke
from .spools import Input


class DeviceName(Input):
    name: str = Field(min_length=1, max_length=120)


def browser_only(request: Request, response: Response):
    # Device credentials never authorize administration. The deployment must still
    # restrict the browser surface to trusted users, as with inventory/settings.
    response.headers["Cache-Control"] = "no-store"
    if request.headers.get("authorization"):
        raise HTTPException(403, "Geräteschlüssel erlauben keine Geräteverwaltung")
    if request.headers.get("sec-fetch-site") == "cross-site":
        raise HTTPException(403, "Seitenübergreifender Zugriff nicht erlaubt")
    origin = request.headers.get("origin")
    if origin and origin != str(request.base_url).rstrip("/"):
        raise HTTPException(403, "Fremder Ursprung nicht erlaubt")


def get_device(db, device_id):
    item = db.one("""SELECT d.id, d.name, d.type_id, t.label AS type_label,
                            d.created_at, d.revoked_at
                     FROM devices d JOIN device_types t ON t.id = d.type_id WHERE d.id = ?""",
                  (device_id,))
    if not item:
        raise HTTPException(404, "Gerät nicht gefunden")
    item["status"] = "revoked" if item["revoked_at"] else "registered"
    item["connections"] = db.all("""
        SELECT c.id, c.method_id, m.label AS method_label, c.created_at, c.revoked_at
        FROM device_connections c JOIN connection_methods m ON m.id = c.method_id
        WHERE c.device_id = ? ORDER BY c.created_at, c.id
        """, (device_id,))
    return item


def management_router(database):
    router = APIRouter(prefix="/settings/devices", tags=["Geräteverwaltung"],
                       dependencies=[Depends(browser_only)])

    @router.get("")
    def list_devices():
        with database.connect() as db:
            return [get_device(db, row["id"]) for row in db.all(
                "SELECT id FROM devices ORDER BY created_at DESC, id")]

    @router.post("", status_code=201)
    def register_scale(data: DeviceName):
        with database.connect(write=True) as db:
            device_id, secret = provision(db, data.name)
            return {"device": get_device(db, device_id), "api_key": secret}

    @router.patch("/{device_id}")
    def rename(device_id: UUID, data: DeviceName):
        with database.connect(write=True) as db:
            identity = str(device_id)
            get_device(db, identity)
            db.execute("UPDATE devices SET name = ? WHERE id = ?", (data.name, identity))
            # Keep the legacy key label consistent for existing local tooling.
            db.execute("UPDATE device_keys SET name = ? WHERE connection_id IN "
                       "(SELECT id FROM device_connections WHERE device_id = ?)", (data.name, identity))
            return get_device(db, identity)

    @router.post("/{device_id}/revoke")
    def revoke_device(device_id: UUID):
        with database.connect(write=True) as db:
            identity = str(device_id)
            get_device(db, identity)
            revoke(db, identity)
            return get_device(db, identity)

    return router
