CREATE TABLE firmware_releases (
    id TEXT PRIMARY KEY,
    version INTEGER NOT NULL UNIQUE,
    hardware TEXT NOT NULL,
    manifest TEXT NOT NULL,
    signature TEXT NOT NULL,
    image BYTEA NOT NULL,
    created_at TEXT NOT NULL,
    uploaded_by TEXT NOT NULL
);
CREATE TABLE device_firmware (
    device_id TEXT PRIMARY KEY REFERENCES devices(id),
    version INTEGER NOT NULL,
    hardware TEXT NOT NULL,
    seen_at TEXT NOT NULL
);
CREATE TABLE firmware_jobs (
    id TEXT PRIMARY KEY,
    device_id TEXT NOT NULL REFERENCES devices(id),
    release_id TEXT NOT NULL REFERENCES firmware_releases(id),
    status TEXT NOT NULL CHECK (status IN ('queued','downloading','rebooting','succeeded','failed','expired','cancelled')),
    progress INTEGER NOT NULL DEFAULT 0 CHECK (progress BETWEEN 0 AND 100),
    error TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    expires_at INTEGER NOT NULL,
    approved_by TEXT NOT NULL
);
CREATE UNIQUE INDEX firmware_one_active_job ON firmware_jobs(device_id)
    WHERE status IN ('queued','downloading','rebooting');
