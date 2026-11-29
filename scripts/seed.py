"""
Seed 10 dealerships with generated inventory. Every vehicle goes through InventoryService,
so each one lands in MySQL and in the vector index.

Usage (from project root):  python -m scripts.seed [--force]
  --force  wipes existing dealerships and vehicles first (vector index is cleared too).
"""

import argparse
import datetime
import random
import sys

from sqlalchemy import delete, func, select

from app.config import get_settings
from app.db import create_db_engine, init_db, make_session_factory
from app.embeddings import build_embedder
from app.inventory_service import InventoryService
from app.models import Dealership, Vehicle
from app.vector_store import VehicleVectorStore

DEALERSHIPS = [
    ("Summit Auto Group", "Denver", "CO", "1200 Lincoln St", "303-555-0101"),
    ("Harborline Motors", "Seattle", "WA", "880 Pier Ave", "206-555-0102"),
    ("Prairie Wheels", "Omaha", "NE", "41 Dodge Blvd", "402-555-0103"),
    ("Bayside Autohaus", "Tampa", "FL", "2550 Gulf Rd", "813-555-0104"),
    ("Cedar Ridge Cars", "Austin", "TX", "700 Hill Country Dr", "512-555-0105"),
    ("Lakeshore Vehicles", "Chicago", "IL", "310 Michigan Ave", "312-555-0106"),
    ("Desert Sun Auto", "Phoenix", "AZ", "9000 Cactus Rd", "602-555-0107"),
    ("Granite State Motors", "Boston", "MA", "15 Commonwealth Ave", "617-555-0108"),
    ("Magnolia Motor Co.", "Atlanta", "GA", "1800 Peachtree Pkwy", "404-555-0109"),
    ("Northwind Auto Mall", "Minneapolis", "MN", "520 Nicollet Mall", "612-555-0110"),
]

# (make, model, body, fuel, transmission, base price USD)
CATALOG = [
    ("Toyota", "Camry", "sedan", "gasoline", "automatic", 27000),
    ("Honda", "Civic", "sedan", "gasoline", "automatic", 24000),
    ("Toyota", "RAV4", "suv", "hybrid", "automatic", 33000),
    ("Honda", "CR-V", "suv", "gasoline", "automatic", 32000),
    ("Ford", "F-150", "truck", "gasoline", "automatic", 42000),
    ("Chevrolet", "Silverado 1500", "truck", "gasoline", "automatic", 41000),
    ("Tesla", "Model 3", "sedan", "electric", "automatic", 38000),
    ("Tesla", "Model Y", "suv", "electric", "automatic", 43000),
    ("Hyundai", "Ioniq 5", "suv", "electric", "automatic", 40000),
    ("Subaru", "Outback", "wagon", "gasoline", "cvt", 31000),
    ("Mazda", "CX-5", "suv", "gasoline", "automatic", 30000),
    ("Volkswagen", "Jetta", "sedan", "gasoline", "automatic", 22000),
    ("Jeep", "Wrangler", "suv", "gasoline", "manual", 37000),
    ("BMW", "3 Series", "sedan", "gasoline", "automatic", 45000),
    ("Mercedes-Benz", "GLC", "suv", "gasoline", "automatic", 52000),
    ("Kia", "Telluride", "suv", "gasoline", "automatic", 40000),
    ("Ford", "Mustang", "coupe", "gasoline", "manual", 38000),
    ("Chevrolet", "Bolt EV", "hatchback", "electric", "automatic", 26000),
]
COLORS = ["White", "Black", "Silver", "Gray", "Blue", "Red", "Green", "Pearl White", "Midnight Blue"]
TRIMS = ["Base", "LE", "SE", "XLE", "Limited", "Sport", "Touring", "Platinum"]
NOTES = [
    "One owner, full service history.",
    "Certified pre-owned with extended powertrain warranty.",
    "Great fuel economy, well maintained.",
    "Tow package and roof rails included.",
    "Recently serviced, new tires.",
    "Low miles for its age.",
    "Clean Carfax, no accidents reported.",
    "Heated seats and adaptive cruise control.",
]
VIN_ALPHABET = "ABCDEFGHJKLMNPRSTUVWXYZ0123456789"


def _vin(rng: random.Random) -> str:
    return "".join(rng.choice(VIN_ALPHABET) for _ in range(17))


def _vehicle(rng: random.Random, dealership_id: int, year_now: int) -> dict:
    make, model, body, fuel, trans, base = rng.choice(CATALOG)
    year = rng.randint(year_now - 7, year_now)
    age = year_now - year
    price = int(base * (1 - 0.06 * age) * rng.uniform(0.92, 1.08))
    price = max(price, 6000)
    condition = "new" if age == 0 and rng.random() < 0.5 else ("certified" if age <= 3 and rng.random() < 0.4 else "used")
    status = rng.choices(["available", "reserved", "sold"], weights=[85, 10, 5])[0]
    return {
        "dealership_id": dealership_id,
        "vin": _vin(rng),
        "make": make,
        "model": model,
        "year": year,
        "trim": rng.choice(TRIMS),
        "body_type": body,
        "fuel_type": fuel,
        "transmission": trans,
        "color": rng.choice(COLORS),
        "mileage": 0 if condition == "new" else int(age * rng.uniform(9000, 14000)),
        "price_usd": price,
        "condition": condition,
        "status": status,
        "description": rng.choice(NOTES),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true", help="wipe existing data first")
    parser.add_argument("--vehicles-per-dealership", type=int, default=6)
    args = parser.parse_args()

    settings = get_settings()
    engine = create_db_engine(settings.database_url)
    init_db(engine)
    session_factory = make_session_factory(engine)
    vectors = VehicleVectorStore(settings.chroma_path, settings.chroma_collection, build_embedder(settings))

    with session_factory() as session:
        existing = session.scalar(select(func.count()).select_from(Dealership))
        if existing and not args.force:
            print(f"Database already has {existing} dealerships. Re-run with --force to reseed.")
            sys.exit(0)
        if existing:
            vehicle_ids = list(session.scalars(select(Vehicle.id)))
            vectors.delete_vehicles(vehicle_ids)
            session.execute(delete(Vehicle))
            session.execute(delete(Dealership))
            session.commit()
            print(f"Cleared {existing} dealerships and {len(vehicle_ids)} vehicles.")

        svc = InventoryService(session, vectors)
        rng = random.Random(42)
        year_now = datetime.date.today().year
        total = failed = 0
        for name, city, state, address, phone in DEALERSHIPS:
            dealer = svc.create_dealership({"name": name, "city": city, "state": state, "address": address, "phone": phone})
            for _ in range(args.vehicles_per_dealership):
                vehicle = svc.create_vehicle(_vehicle(rng, dealer.id, year_now))
                total += 1
                if vehicle.vector_sync_status != "synced":
                    failed += 1
            print(f"  {name} ({city}, {state}): {args.vehicles_per_dealership} vehicles")

    print(f"Seeded {len(DEALERSHIPS)} dealerships and {total} vehicles. Vector sync failures: {failed}.")


if __name__ == "__main__":
    main()
