ALTER TABLE spools ADD COLUMN legacy_condition VARCHAR(60);
UPDATE spools SET legacy_condition = condition
    WHERE condition IS NOT NULL AND LOWER(TRIM(condition)) NOT IN ('neu', 'angebrochen', 'unbekannt', '');
UPDATE spools SET condition = CASE LOWER(TRIM(condition))
    WHEN 'neu' THEN 'neu'
    WHEN 'angebrochen' THEN 'angebrochen'
    ELSE 'unbekannt'
END;

CREATE TABLE device_keys (
    id TEXT PRIMARY KEY,
    name VARCHAR(120) NOT NULL,
    secret_hash VARCHAR(64) NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    revoked_at TEXT
);
CREATE TABLE device_measurements (
    id TEXT PRIMARY KEY,
    device_id TEXT NOT NULL REFERENCES device_keys(id),
    request_id TEXT NOT NULL,
    spool_id TEXT NOT NULL REFERENCES spools(id),
    assignment_id TEXT NOT NULL REFERENCES nfc_assignments(id),
    gross_weight_g DOUBLE PRECISION NOT NULL CHECK (gross_weight_g >= 0 AND gross_weight_g <= 2000),
    tare_weight_g DOUBLE PRECISION NOT NULL CHECK (tare_weight_g >= 0),
    proposed_remaining_weight_g DOUBLE PRECISION NOT NULL CHECK (proposed_remaining_weight_g >= 0),
    spool_updated_at TEXT NOT NULL,
    created_at TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('pending', 'confirmed', 'discarded')),
    decided_at TEXT,
    previous_remaining_weight_g DOUBLE PRECISION,
    UNIQUE (device_id, request_id)
);
CREATE INDEX measurement_spool ON device_measurements(spool_id);
