CREATE TABLE preferred_manufacturers (
    settings_owner TEXT NOT NULL,
    manufacturer_id TEXT NOT NULL REFERENCES manufacturers(id) ON DELETE CASCADE,
    PRIMARY KEY (settings_owner, manufacturer_id)
);
