import re

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .catalog import CATALOG
from .db import new_id, timestamp


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)


class TagCreate(Input):
    uid: str = Field(max_length=100)

    @field_validator("uid")
    @classmethod
    def normalize_uid(cls, uid):
        normalized = re.sub(r"[-: ]", "", uid).upper()
        if not re.fullmatch(r"[0-9A-F]{4,80}", normalized) or len(normalized) % 2:
            raise ValueError("UID muss aus 2 bis 40 Hexadezimal-Bytes bestehen")
        return normalized


SPOOLS = f"""
    WITH catalog AS ({CATALOG})
    SELECT s.id, s.variant_id AS product_id, c.brand, c.name, c.material, c.color_name AS color,
           c.color_hex, c.brand || ' ' || c.name AS product,
           s.initial_weight_g, s.remaining_weight_g, s.tare_weight_g, s.location,
           COALESCE(s.condition, 'unbekannt') AS condition, s.legacy_condition, s.created_at, s.updated_at, s.deleted_at AS archived_at,
           n.uid AS nfc_uid, n.id AS nfc_assignment_id
    FROM spools s JOIN catalog c ON c.id = s.variant_id
    LEFT JOIN nfc_assignments n ON n.spool_id = s.id AND n.ended_at IS NULL
"""


def require_spool(db, spool_id):
    spool = db.one(SPOOLS + " WHERE s.deleted_at IS NULL AND s.id = ?", (spool_id,))
    if spool is None:
        raise HTTPException(404, "Spule nicht gefunden")
    return spool


def link_nfc(db, spool_id, uid):
    spool = require_spool(db, spool_id)
    if spool["nfc_uid"] != uid:
        if db.one("SELECT id FROM nfc_assignments WHERE uid = ? AND ended_at IS NULL", (uid,)):
            raise HTTPException(409, "Dieser NFC-Tag gehört bereits zu einer anderen Spule")
        now = timestamp()
        db.execute("UPDATE nfc_assignments SET ended_at = ? WHERE spool_id = ? AND ended_at IS NULL", (now, spool_id))
        db.execute("INSERT INTO nfc_assignments VALUES (?, ?, ?, ?, NULL)", (new_id(), spool_id, uid, now))
    return {"uid": uid, "spool_id": spool_id}
