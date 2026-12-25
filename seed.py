import json
from pathlib import Path
from database import Dish, Restaurant, SessionLocal, init_db

DATA_DIR = Path("data/twiggy_genie_v1")


def seed():
    init_db()
    db = SessionLocal()

    try:
        with open(DATA_DIR / "restaurants.json", "r", encoding="utf-8") as f:
            restaurants = json.load(f)

        for r in restaurants:
            obj = Restaurant(
                id=r["id"],
                name=r["name"],
                city=r["city"],
                cuisine=r["cuisine"],
                description=r.get("description", ""),
                lat=float(r["lat"]),
                lng=float(r["lng"]),
                rating=float(r["rating"]),
                open_hours=str(r.get("open_hours", "")),
                is_open=bool(r.get("is_open", True)),
                price_band=int(r.get("price_band", 2)),
            )
            db.merge(obj)
        db.commit()
        print(f"Seeded {len(restaurants)} restaurants.")

        with open(DATA_DIR / "dishes.json", "r", encoding="utf-8") as f:
            dishes = json.load(f)

        for d in dishes:
            allergens = d.get("allergens", [])
            if isinstance(allergens, str):
                allergens = [a.strip().lower() for a in allergens.split(";") if a.strip()]
            else:
                allergens = [str(a).strip().lower() for a in allergens]

            obj = Dish(
                id=d["id"],
                restaurant_id=d["restaurant_id"],
                name=d["name"],
                veg_type=str(d.get("veg_type", "veg")).lower(),
                jain_friendly=bool(d.get("jain_friendly", False)),
                spice_level=int(d.get("spice_level", 1)),
                allergens=allergens,
                price=int(d["price"]),
                prep_minutes=int(d.get("prep_minutes", 20)),
                rating=float(d.get("rating", 4.0)),
            )
            db.merge(obj)
        db.commit()
        print(f"Seeded {len(dishes)} dishes.")
    finally:
        db.close()


if __name__ == "__main__":
    seed()