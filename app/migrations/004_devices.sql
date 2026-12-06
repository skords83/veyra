CREATE TABLE device_types (
    id TEXT PRIMARY KEY,
    label TEXT NOT NULL
);
INSERT INTO device_types VALUES ('filament_scale', 'Filamentwaage');
INSERT INTO device_types VALUES ('printer', '3D-Drucker');
INSERT INTO device_types VALUES ('other', 'Weitere Geräte');
CREATE TABLE connection_methods (
    id TEXT PRIMARY KEY,
    label TEXT NOT NULL
);
INSERT INTO connection_methods VALUES ('veyra_api_key', 'Veyra-Geräte-API');
CREATE TABLE devices (
    id TEXT PRIMARY KEY,
    name VARCHAR(120) NOT NULL CHECK (LENGTH(TRIM(name)) BETWEEN 1 AND 120),
    type_id TEXT NOT NULL REFERENCES device_types(id),
    created_at TEXT NOT NULL,
    revoked_at TEXT
);
CREATE TABLE device_connections (
    id TEXT PRIMARY KEY,
    device_id TEXT NOT NULL REFERENCES devices(id),
    method_id TEXT NOT NULL REFERENCES connection_methods(id),
    created_at TEXT NOT NULL,
    revoked_at TEXT
);
CREATE INDEX device_connection_device ON device_connections(device_id);
INSERT INTO devices (id, name, type_id, created_at, revoked_at)
    SELECT id, name, 'filament_scale', created_at, revoked_at FROM device_keys;
INSERT INTO device_connections (id, device_id, method_id, created_at, revoked_at)
    SELECT id, id, 'veyra_api_key', created_at, revoked_at FROM device_keys;
ALTER TABLE device_keys ADD COLUMN connection_id TEXT REFERENCES device_connections(id);
UPDATE device_keys SET connection_id = id;
CREATE UNIQUE INDEX device_key_connection ON device_keys(connection_id);
