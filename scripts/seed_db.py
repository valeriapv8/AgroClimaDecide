"""Inserta en SQLite los ~200 lotes simulados de la campaña en curso (2026-27).

Uso:
    .venv\\Scripts\\python.exe scripts/seed_db.py
"""

import json
import sys
from pathlib import Path

from sqlalchemy import delete

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from app.db import SessionLocal, init_db  # noqa: E402
from app.models import Lot  # noqa: E402
from app.seed.generate_lots import generate_lots  # noqa: E402


def seed_live_campaign(campaign_start_year: int = 2026, n: int = 200, zone_id: str = "san_julian") -> int:
    """Reemplaza los lotes simulados de la zona en BD e inserta los de la campaña en curso."""
    init_db()
    lots = generate_lots(campaign_start_year=campaign_start_year, n=n, zone_id=zone_id)

    with SessionLocal() as db:
        db.execute(
            delete(Lot).where(Lot.zone_id == zone_id, Lot.data_origin == "simulated")
        )
        for item in lots:
            db.add(
                Lot(
                    zone_id=item["zone_id"],
                    owner_ref=item["owner_ref"],
                    hectares=item["hectares"],
                    sowing_date=item["sowing_date"],
                    cycle_days=item["cycle_days"],
                    cycle_days_assumption=item["cycle_days_assumption"],
                    geometry_geojson=json.dumps(item["geometry_geojson"]),
                    geometry_source=item["geometry_source"],
                    data_origin=item["data_origin"],
                )
            )
        db.commit()
    return len(lots)


if __name__ == "__main__":
    inserted = seed_live_campaign()
    print(f"Insertados {inserted} lotes simulados (campaña 2026-27) en la BD.")
