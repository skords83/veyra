CREATE TABLE device_pairings (
    code TEXT PRIMARY KEY,
    secret_hash TEXT NOT NULL UNIQUE,
    created_at BIGINT NOT NULL,
    expires_at BIGINT NOT NULL,
    approved_name TEXT,
    consumed_at BIGINT
);
CREATE INDEX device_pairings_created ON device_pairings(created_at);
