CREATE TABLE manufacturers (
    id TEXT PRIMARY KEY,
    name VARCHAR(150) NOT NULL,
    aliases TEXT NOT NULL DEFAULT '[]'
);
CREATE TABLE filament_products (
    id TEXT PRIMARY KEY,
    manufacturer_id TEXT NOT NULL REFERENCES manufacturers(id),
    name VARCHAR(250) NOT NULL,
    material VARCHAR(100),
    sku VARCHAR(150)
);
CREATE TABLE variants (
    id TEXT PRIMARY KEY,
    filament_id TEXT NOT NULL REFERENCES filament_products(id),
    color_name VARCHAR(150),
    color_hex VARCHAR(7),
    source TEXT NOT NULL
);
CREATE TABLE spools (
    id TEXT PRIMARY KEY,
    variant_id TEXT NOT NULL REFERENCES variants(id),
    initial_weight_g DOUBLE PRECISION NOT NULL CHECK (initial_weight_g > 0),
    remaining_weight_g DOUBLE PRECISION CHECK (remaining_weight_g >= 0 AND remaining_weight_g <= initial_weight_g),
    tare_weight_g DOUBLE PRECISION CHECK (tare_weight_g >= 0),
    location VARCHAR(120) NOT NULL,
    condition VARCHAR(60),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    deleted_at TEXT
);
CREATE TABLE nfc_assignments (
    id TEXT PRIMARY KEY,
    spool_id TEXT NOT NULL REFERENCES spools(id),
    uid VARCHAR(80) NOT NULL,
    assigned_at TEXT NOT NULL,
    ended_at TEXT
);
CREATE UNIQUE INDEX active_uid ON nfc_assignments(uid) WHERE ended_at IS NULL;
CREATE UNIQUE INDEX active_spool ON nfc_assignments(spool_id) WHERE ended_at IS NULL;
CREATE TABLE catalog_overrides (
    variant_id TEXT NOT NULL REFERENCES variants(id),
    field TEXT NOT NULL,
    value TEXT,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (variant_id, field)
);
CREATE TABLE source_records (
    source TEXT NOT NULL,
    external_id TEXT NOT NULL,
    variant_id TEXT NOT NULL REFERENCES variants(id),
    revision TEXT NOT NULL,
    source_path TEXT NOT NULL,
    checksum TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (source, external_id)
);
CREATE TABLE import_runs (
    id TEXT PRIMARY KEY,
    revision TEXT NOT NULL,
    created_at TEXT NOT NULL,
    report TEXT NOT NULL
);
CREATE INDEX spool_variant ON spools(variant_id);
CREATE INDEX variant_product ON variants(filament_id);
