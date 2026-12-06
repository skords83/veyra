from typing import Annotated

from fastapi import APIRouter, HTTPException
from pydantic import Field, StringConstraints

from .spools import Input

INSTALLATION_OWNER = "installation"
ManufacturerId = Annotated[str, StringConstraints(min_length=1, max_length=250)]


class BrandPreferences(Input):
    manufacturer_ids: list[ManufacturerId] = Field(max_length=1000)


def preferred_ids(db):
    return [row["manufacturer_id"] for row in db.all(
        "SELECT manufacturer_id FROM preferred_manufacturers WHERE settings_owner = ? "
        "ORDER BY manufacturer_id",
        (INSTALLATION_OWNER,),
    )]


def settings_router(database):
    router = APIRouter()

    @router.get("/manufacturers")
    def manufacturers():
        with database.connect() as db:
            return db.all("SELECT id, name FROM manufacturers ORDER BY LOWER(name), id")

    @router.get("/settings/filament-brands", response_model=BrandPreferences)
    def get_preferences():
        with database.connect() as db:
            return {"manufacturer_ids": preferred_ids(db)}

    @router.put("/settings/filament-brands", response_model=BrandPreferences)
    def put_preferences(data: BrandPreferences):
        ids = set(data.manufacturer_ids)
        with database.connect(write=True) as db:
            known = {row["id"] for row in db.all("SELECT id FROM manufacturers")}
            if ids - known:
                raise HTTPException(422, "Ein ausgewählter Hersteller ist nicht mehr im Katalog vorhanden.")
            db.execute("DELETE FROM preferred_manufacturers WHERE settings_owner = ?", (INSTALLATION_OWNER,))
            for manufacturer_id in sorted(ids):
                db.execute(
                    "INSERT INTO preferred_manufacturers VALUES (?, ?)",
                    (INSTALLATION_OWNER, manufacturer_id),
                )
        return {"manufacturer_ids": sorted(ids)}

    return router
