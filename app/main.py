from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, Query, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import Field, StringConstraints, field_validator, model_validator

from .auth import install_auth
from .catalog import CATALOG, create_local_color, create_manual, matching_color, set_overrides
from .db import Database, new_id, timestamp
from .firmware import firmware_routers
from .devices import device_router
from .device_management import management_router
from .pairing import pairing_routers
from .settings import INSTALLATION_OWNER, settings_router
from .spools import Input, SPOOLS, TagCreate, link_nfc, require_spool

ROOT = Path(__file__).resolve().parents[1]
Brand = Annotated[str, StringConstraints(min_length=1, max_length=150)]
Name = Annotated[str, StringConstraints(min_length=1, max_length=250)]
Material = Annotated[str, StringConstraints(min_length=1, max_length=100)]
Hex = Annotated[str, StringConstraints(pattern=r"^#[0-9a-fA-F]{6}$")]


class ProductPatch(Input):
    brand: Brand | None = None
    name: Name | None = None
    material: Material | None = None
    color_name: Brand | None = None
    color_hex: Hex | None = None

    @model_validator(mode="after")
    def required_names(self):
        for field in ("brand", "name"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} darf nicht leer sein")
        return self


class ProductCreate(ProductPatch):
    brand: Brand
    name: Name


class ColorCreate(Input):
    color_name: Brand
    color_hex: Hex | None = None


class SpoolCreate(Input):
    product_id: str = Field(min_length=1, max_length=100)
    initial_weight_g: float = Field(gt=0)
    remaining_weight_g: float | None = Field(default=None, ge=0)
    tare_weight_g: float | None = Field(default=None, ge=0)
    location: str = Field(default="Regal", max_length=120)
    condition: Literal["neu", "angebrochen", "unbekannt"] = "unbekannt"

    @field_validator("condition", mode="before")
    @classmethod
    def normalize_condition(cls, value):
        if value is None:
            return "unbekannt"
        if isinstance(value, str):
            return value.strip().lower() or "unbekannt"
        return value

    @model_validator(mode="after")
    def check_weight(self):
        if self.remaining_weight_g is not None and self.remaining_weight_g > self.initial_weight_g:
            raise ValueError("Restmenge darf die Nennfüllmenge nicht überschreiten")
        return self


class BatchCreate(SpoolCreate):
    quantity: int = Field(ge=1, le=100)


class WeightUpdate(Input):
    remaining_weight_g: float | None = Field(ge=0)


def require_product(db, variant_id):
    variant = db.one("SELECT source FROM variants WHERE id = ?", (variant_id,))
    if variant is None:
        raise HTTPException(404, "Filament nicht gefunden")
    return variant


def insert_spools(db, data, count):
    require_product(db, data.product_id)
    now = timestamp()
    ids = [new_id() for _ in range(count)]
    for spool_id in ids:
        db.execute(
            """INSERT INTO spools (
                id, variant_id, initial_weight_g, remaining_weight_g, tare_weight_g,
                location, condition, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (spool_id, data.product_id, data.initial_weight_g, data.remaining_weight_g,
             data.tare_weight_g, data.location, data.condition, now, now),
        )
    return ids


def create_app(database=None):
    database = database or Database.from_env()

    @asynccontextmanager
    async def lifespan(_app):
        database.migrate()
        yield

    app = FastAPI(title="Veyra", version="0.3.0", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    install_auth(app, database)
    @app.exception_handler(RequestValidationError)
    async def validation_error(_request, error):
        details = [{key: entry[key] for key in ("loc", "msg", "type")} for entry in error.errors()]
        return JSONResponse(status_code=422, content={"detail": details})

    for router in firmware_routers(database):
        app.include_router(router)
    app.include_router(device_router(database))
    app.include_router(management_router(database))
    for router in pairing_routers(database):
        app.include_router(router)
    app.include_router(settings_router(database))
    app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")

    @app.get("/login", include_in_schema=False)
    def login_page():
        return FileResponse(ROOT / "static/login.html")

    @app.get("/", include_in_schema=False)
    def home():
        return FileResponse(ROOT / "static/index.html")

    @app.get("/ofd-license", include_in_schema=False)
    def ofd_license():
        return FileResponse(ROOT / "docs/open-filament-database.LICENSE", media_type="text/plain")

    @app.get("/health")
    def health():
        try:
            with database.connect() as db:
                db.one("SELECT version FROM schema_migrations LIMIT 1")
        except Exception as error:
            raise HTTPException(503, "Datenbank nicht bereit") from error
        return {"status": "ok"}

    @app.get("/products")
    def products(
        response: Response,
        q: str = Query("", max_length=200),
        brand: str = Query("", max_length=150),
        material: str = Query("", max_length=100),
        source: Literal["", "manual", "ofd", "local"] = "",
        limit: int = Query(30, ge=1, le=100),
        offset: int = Query(0, ge=0),
        scope: Literal["all", "preferred"] = "all",
        include_total: bool = False,
    ):
        query = """SELECT catalog.*, pm.manufacturer_id IS NOT NULL AS preferred
                   FROM catalog LEFT JOIN preferred_manufacturers pm
                   ON pm.manufacturer_id = catalog.manufacturer_id AND pm.settings_owner = ?
                   WHERE 1=1"""
        args = [INSTALLATION_OWNER]
        if scope == "preferred" and not q.strip():
            query += " AND pm.manufacturer_id IS NOT NULL"
        for term in q.lower().split():
            query += """ AND LOWER(brand || ' ' || name || ' ' ||
                COALESCE(material, '') || ' ' || COALESCE(color_name, '')) LIKE ? ESCAPE '!'"""
            args.append("%" + term.replace("!", "!!").replace("%", "!%").replace("_", "!_") + "%")
        for field, value in (("brand", brand), ("material", material), ("source", source)):
            if value:
                query += f" AND LOWER({field}) = ?"
                args.append(value.strip().lower())
        with database.connect() as db:
            order = "brand, name, color_name, id"
            base = f"WITH catalog AS ({CATALOG})"
            if include_total:
                rows = db.all(
                    f"""{base}, matches AS ({query}),
                        page AS (SELECT * FROM matches ORDER BY {order} LIMIT ? OFFSET ?),
                        totals AS (SELECT COUNT(*) AS result_total FROM matches)
                        SELECT page.*, totals.result_total FROM totals LEFT JOIN page ON 1=1 ORDER BY {order}""",
                    (*args, limit, offset),
                )
                response.headers["X-Total-Count"] = str(rows[0]["result_total"])
                for row in rows:
                    del row["result_total"]
                rows = [row for row in rows if row["id"] is not None]
            else:
                rows = db.all(f"{base} {query} ORDER BY {order} LIMIT ? OFFSET ?", (*args, limit, offset))
            for row in rows:
                if include_total:
                    row["preferred"] = bool(row["preferred"])
                else:
                    del row["preferred"]
            return rows

    @app.post("/products", status_code=201)
    def create_product(data: ProductCreate):
        with database.connect(write=True) as db:
            return {"id": create_manual(db, data.model_dump())}

    @app.post("/filament-products/{filament_id}/variants", status_code=201)
    def add_color(filament_id: str, data: ColorCreate):
        with database.connect(write=True) as db:
            if not db.one("SELECT id FROM filament_products WHERE id = ?", (filament_id,)):
                raise HTTPException(404, "Produktlinie nicht gefunden")
            if matching_color(db, filament_id, data.color_name):
                raise HTTPException(409, "Diese Farbe ist in der Produktlinie bereits vorhanden.")
            return create_local_color(db, filament_id, data.color_name, data.color_hex)

    @app.get("/products/{variant_id}")
    def product(variant_id: str):
        with database.connect() as db:
            require_product(db, variant_id)
            data = db.one(f"SELECT * FROM ({CATALOG}) catalog WHERE id = ?", (variant_id,))
            data["provenance"] = db.one(
                """SELECT source, external_id, revision, source_path, checksum, fetched_at, updated_at
                   FROM source_records WHERE variant_id = ?""",
                (variant_id,),
            )
            data["overrides"] = {
                row["field"]: row["value"] for row in db.all(
                    "SELECT field, value FROM catalog_overrides WHERE variant_id = ?", (variant_id,)
                )
            }
            return data

    @app.patch("/products/{variant_id}")
    def update_product(variant_id: str, data: ProductPatch):
        with database.connect(write=True) as db:
            variant = require_product(db, variant_id)
            changes = data.model_dump(exclude_unset=True)
            if variant["source"] == "local":
                if changes.keys() - {"color_hex"}:
                    raise HTTPException(422, "Bei lokalen Ergänzungen ist der Farbcode bearbeitbar.")
                if "color_hex" in changes:
                    db.execute("UPDATE variants SET color_hex = ? WHERE id = ?", (data.color_hex, variant_id))
            else:
                set_overrides(db, variant_id, changes)
        return product(variant_id)

    @app.delete("/products/{variant_id}/overrides/{field}", status_code=204)
    def reset_override(variant_id: str, field: Literal["brand", "name", "material", "color_name", "color_hex"]):
        with database.connect(write=True) as db:
            require_product(db, variant_id)
            db.execute("DELETE FROM catalog_overrides WHERE variant_id = ? AND field = ?", (variant_id, field))

    @app.get("/spools")
    def spools(archived: bool = False):
        state = "IS NOT NULL" if archived else "IS NULL"
        with database.connect() as db:
            return db.all(SPOOLS + f" WHERE s.deleted_at {state} ORDER BY s.created_at DESC, s.id")

    @app.post("/spools", status_code=201)
    def create_spool(data: SpoolCreate):
        with database.connect(write=True) as db:
            return {"id": insert_spools(db, data, 1)[0]}

    @app.post("/spools/batch", status_code=201)
    def batch(data: BatchCreate):
        with database.connect(write=True) as db:
            return {"ids": insert_spools(db, data, data.quantity)}

    @app.get("/spools/{spool_id}")
    def spool(spool_id: str):
        with database.connect() as db:
            return require_spool(db, spool_id)

    @app.put("/spools/{spool_id}")
    def update_spool(spool_id: str, data: SpoolCreate):
        with database.connect(write=True) as db:
            require_spool(db, spool_id)
            require_product(db, data.product_id)
            db.execute(
                """UPDATE spools SET variant_id = ?, initial_weight_g = ?, remaining_weight_g = ?,
                   tare_weight_g = ?, location = ?, condition = ?, updated_at = ? WHERE id = ?""",
                (data.product_id, data.initial_weight_g, data.remaining_weight_g, data.tare_weight_g,
                 data.location, data.condition, timestamp(), spool_id),
            )
            return require_spool(db, spool_id)

    @app.patch("/spools/{spool_id}")
    def update_weight(spool_id: str, data: WeightUpdate):
        with database.connect(write=True) as db:
            spool = require_spool(db, spool_id)
            weight = data.remaining_weight_g
            if weight is not None and weight > spool["initial_weight_g"]:
                raise HTTPException(422, "Restmenge darf die Nennfüllmenge nicht überschreiten")
            db.execute("UPDATE spools SET remaining_weight_g = ?, updated_at = ? WHERE id = ?",
                       (weight, timestamp(), spool_id))
            return require_spool(db, spool_id)

    @app.post("/spools/{spool_id}/archive", status_code=204)
    def archive_spool(spool_id: str):
        with database.connect(write=True) as db:
            now = timestamp()
            result = db.execute(
                "UPDATE spools SET deleted_at = ?, updated_at = ? WHERE id = ? AND deleted_at IS NULL",
                (now, now, spool_id),
            )
            if not result.rowcount and not db.one("SELECT id FROM spools WHERE id = ?", (spool_id,)):
                raise HTTPException(404, "Spule nicht gefunden")

    @app.delete("/spools/{spool_id}", status_code=204)
    def delete_spool(spool_id: str):
        with database.connect(write=True) as db:
            require_spool(db, spool_id)
            now = timestamp()
            db.execute("UPDATE spools SET deleted_at = ?, updated_at = ? WHERE id = ?", (now, now, spool_id))
            db.execute("UPDATE nfc_assignments SET ended_at = ? WHERE spool_id = ? AND ended_at IS NULL", (now, spool_id))

    @app.post("/spools/{spool_id}/nfc", status_code=201)
    def assign_nfc(spool_id: str, data: TagCreate):
        with database.connect(write=True) as db:
            return link_nfc(db, spool_id, data.uid)

    @app.delete("/spools/{spool_id}/nfc", status_code=204)
    def unlink_nfc(spool_id: str):
        with database.connect(write=True) as db:
            require_spool(db, spool_id)
            db.execute(
                "UPDATE nfc_assignments SET ended_at = ? WHERE spool_id = ? AND ended_at IS NULL",
                (timestamp(), spool_id),
            )

    return app


app = create_app()
