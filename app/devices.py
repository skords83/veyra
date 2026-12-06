import hashlib
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import Field

from .db import new_id, timestamp
from .spools import SPOOLS, Input, TagCreate, link_nfc, require_spool

bearer = HTTPBearer(auto_error=False)
Credentials = Annotated[HTTPAuthorizationCredentials | None, Security(bearer)]
MAX_GROSS_G = 2000


def key_hash(secret):
    return hashlib.sha256(secret.encode()).hexdigest()


def authenticate(db, credentials):
    device = None
    if credentials and len(credentials.credentials) <= 128:
        device = db.one(
            """SELECT k.id FROM device_keys k
               JOIN device_connections c ON c.id = k.connection_id
               JOIN devices d ON d.id = c.device_id
               WHERE k.secret_hash = ? AND k.revoked_at IS NULL
                 AND c.revoked_at IS NULL AND d.revoked_at IS NULL
                 AND c.method_id = 'veyra_api_key' AND d.type_id = 'filament_scale'""",
            (key_hash(credentials.credentials),),
        )
    if not device:
        raise HTTPException(401, "Geräteschlüssel ungültig", headers={"WWW-Authenticate": "Bearer"})
    return device["id"]


class MeasurementCreate(Input):
    request_id: UUID
    assignment_id: UUID
    gross_weight_g: float = Field(strict=True, ge=0, le=MAX_GROSS_G)


class Decision(Input):
    decision: Literal["confirm", "discard"]


MEASUREMENTS = """
    SELECT id, request_id, spool_id, assignment_id, gross_weight_g, tare_weight_g,
           proposed_remaining_weight_g, status, created_at, decided_at,
           previous_remaining_weight_g
    FROM device_measurements
"""


def device_router(database):
    router = APIRouter(prefix="/api/devices/v1", tags=["Erfassungsgeräte"])

    @router.post("/nfc/lookup")
    def lookup(data: TagCreate, credentials: Credentials):
        with database.connect() as db:
            authenticate(db, credentials)
            spool = db.one(SPOOLS + " WHERE s.deleted_at IS NULL AND n.uid = ?", (data.uid,))
            if not spool:
                raise HTTPException(404, "Keiner aktiven Spule zugeordnet")
            return spool

    @router.put("/spools/{spool_id}/nfc")
    def assign(spool_id: UUID, data: TagCreate, credentials: Credentials):
        with database.connect(write=True) as db:
            authenticate(db, credentials)
            return link_nfc(db, str(spool_id), data.uid)

    @router.post("/measurements")
    def propose(data: MeasurementCreate, credentials: Credentials):
        with database.connect(write=True) as db:
            device_id = authenticate(db, credentials)
            request_id = str(data.request_id)
            assignment_id = str(data.assignment_id)
            existing = db.one(MEASUREMENTS + " WHERE device_id = ? AND request_id = ?",
                              (device_id, request_id))
            if existing:
                if (existing["assignment_id"], existing["gross_weight_g"]) != (assignment_id, data.gross_weight_g):
                    raise HTTPException(409, "Messkennung wurde bereits mit anderen Daten verwendet")
                return existing
            spool = db.one(SPOOLS + " WHERE s.deleted_at IS NULL AND n.id = ?", (assignment_id,))
            if not spool:
                raise HTTPException(404, "Keine aktive NFC-Zuordnung für diese Messung")
            tare = spool["tare_weight_g"]
            if tare is None:
                raise HTTPException(409, "Leergewicht der Spule fehlt")
            remaining = Decimal(str(data.gross_weight_g)) - Decimal(str(tare))
            if not 0 <= remaining <= Decimal(str(spool["initial_weight_g"])):
                raise HTTPException(422, "Bruttogewicht passt nicht zu Leergewicht und Nennfüllmenge")
            measurement_id = new_id()
            db.execute("""
                INSERT INTO device_measurements (
                    id, device_id, request_id, spool_id, assignment_id, gross_weight_g, tare_weight_g,
                    proposed_remaining_weight_g, spool_updated_at, created_at, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending')
                """, (measurement_id, device_id, request_id, spool["id"], assignment_id,
                      data.gross_weight_g, tare, float(remaining), spool["updated_at"], timestamp()))
            return db.one(MEASUREMENTS + " WHERE id = ?", (measurement_id,))

    @router.get("/measurements/{measurement_id}")
    def measurement(measurement_id: UUID, credentials: Credentials):
        with database.connect() as db:
            device_id = authenticate(db, credentials)
            item = db.one(MEASUREMENTS + " WHERE id = ? AND device_id = ?", (str(measurement_id), device_id))
            if not item:
                raise HTTPException(404, "Messung nicht gefunden")
            return item

    @router.post("/measurements/{measurement_id}/decision")
    def decide(measurement_id: UUID, data: Decision, credentials: Credentials):
        with database.connect(write=True) as db:
            device_id = authenticate(db, credentials)
            item = db.one("SELECT * FROM device_measurements WHERE id = ? AND device_id = ?",
                          (str(measurement_id), device_id))
            if not item:
                raise HTTPException(404, "Messung nicht gefunden")
            status = "confirmed" if data.decision == "confirm" else "discarded"
            if item["status"] == status:
                return db.one(MEASUREMENTS + " WHERE id = ?", (item["id"],))
            if item["status"] != "pending":
                raise HTTPException(409, "Messung wurde bereits entschieden")
            now = timestamp()
            previous = None
            if status == "confirmed":
                spool = require_spool(db, item["spool_id"])
                if (spool["updated_at"], spool["nfc_assignment_id"]) != (
                    item["spool_updated_at"], item["assignment_id"]
                ):
                    raise HTTPException(409, "Spule oder NFC-Zuordnung wurde geändert. Bitte erneut messen.")
                previous = spool["remaining_weight_g"]
                db.execute("UPDATE spools SET remaining_weight_g = ?, updated_at = ? WHERE id = ?",
                           (item["proposed_remaining_weight_g"], now, item["spool_id"]))
            db.execute("""
                UPDATE device_measurements SET status = ?, decided_at = ?, previous_remaining_weight_g = ?
                WHERE id = ?
                """, (status, now, previous, item["id"]))
            return db.one(MEASUREMENTS + " WHERE id = ?", (item["id"],))

    return router
