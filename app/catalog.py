from .db import new_id, timestamp

FIELDS = ("brand", "name", "material", "color_name", "color_hex")

# A present override can explicitly clear a nullable field.
def effective(field, original):
    return (
        f"CASE WHEN o_{field}.variant_id IS NULL THEN {original} "
        f"ELSE o_{field}.value END AS {field}"
    )


CATALOG = "SELECT v.id, v.source, " + ", ".join(
    effective(field, original) for field, original in zip(
        FIELDS, ("m.name", "p.name", "p.material", "v.color_name", "v.color_hex")
    )
) + """
    FROM variants v JOIN filament_products p ON p.id = v.filament_id
    JOIN manufacturers m ON m.id = p.manufacturer_id
""" + " ".join(
    f"LEFT JOIN catalog_overrides o_{field} ON o_{field}.variant_id = v.id "
    f"AND o_{field}.field = '{field}'" for field in FIELDS
)


def create_manual(db, data):
    manufacturer = db.one(
        "SELECT id FROM manufacturers WHERE name = ? AND id LIKE 'manual:%'",
        (data["brand"],),
    )
    manufacturer_id = manufacturer["id"] if manufacturer else f"manual:{new_id()}"
    if manufacturer is None:
        db.execute("INSERT INTO manufacturers (id, name) VALUES (?, ?)", (manufacturer_id, data["brand"]))
    product_id = new_id()
    variant_id = new_id()
    db.execute(
        "INSERT INTO filament_products (id, manufacturer_id, name, material) VALUES (?, ?, ?, ?)",
        (product_id, manufacturer_id, data["name"], data["material"]),
    )
    db.execute(
        "INSERT INTO variants VALUES (?, ?, ?, ?, 'manual')",
        (variant_id, product_id, data["color_name"], data["color_hex"]),
    )
    return variant_id


def set_overrides(db, variant_id, changes):
    for field, value in changes.items():
        db.execute(
            """INSERT INTO catalog_overrides VALUES (?, ?, ?, ?)
            ON CONFLICT (variant_id, field) DO UPDATE
            SET value = excluded.value, updated_at = excluded.updated_at""",
            (variant_id, field, value, timestamp()),
        )
