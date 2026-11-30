"""
Seed sample data. Every listing goes through ListingService, so it lands in MySQL and the vector index.

Datasets:
  vehicles   10 car dealerships with 6 vehicles each
  apartments 3 apartment communities with 5 units each
  all        both (default)

Usage (from project root):  python -m scripts.seed [--dataset all] [--force]
  --force  wipes all organizations and listings first (the vector index is cleared too).
"""

import argparse
import datetime
import random
import sys

from sqlalchemy import delete, func, select

from app.config import get_settings
from app.db import create_db_engine, init_db, make_session_factory
from app.embeddings import build_embedder
from app.listing_service import ListingService
from app.models import Listing, Organization
from app.vector_store import ListingVectorStore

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

PROPERTIES = [
    ("Maple Court Apartments", "Denver", "CO", "500 Maple St", "303-555-0201"),
    ("Riverside Lofts", "Portland", "OR", "75 River Rd", "503-555-0202"),
    ("Oakview Residences", "Charlotte", "NC", "1200 Oak Ave", "704-555-0203"),
]

# (make, model, body, fuel, transmission, base price USD)
VEHICLE_CATALOG = [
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
    ("Kia", "Telluride", "suv", "gasoline", "automatic", 40000),
    ("Ford", "Mustang", "coupe", "gasoline", "manual", 38000),
    ("Chevrolet", "Bolt EV", "hatchback", "electric", "automatic", 26000),
]
COLORS = ["White", "Black", "Silver", "Gray", "Blue", "Red", "Green", "Pearl White", "Midnight Blue"]
TRIMS = ["Base", "LE", "SE", "XLE", "Limited", "Sport", "Touring", "Platinum"]
VEHICLE_NOTES = [
    "One owner, full service history.",
    "Certified pre-owned with extended powertrain warranty.",
    "Great fuel economy, well maintained.",
    "Tow package and roof rails included.",
    "Clean history report, no accidents reported.",
]
PET_POLICIES = ["Cats and dogs allowed", "Cats only", "Dogs under 40 lb", "No pets"]
LEASE_TERMS = ["month-to-month", "6 months", "12 months", "18 months"]
AMENITIES = [
    "Gym, parking, laundry in unit",
    "Pool, package lockers, bike storage",
    "Rooftop deck, in-unit dishwasher",
    "Covered parking, fitness center, pet spa",
]
APARTMENT_NOTES = ["Recently renovated kitchen.", "Quiet courtyard-facing unit.", "Corner unit with extra light."]
STATUS_CHOICES = ["available", "reserved", "unavailable"]
STATUS_WEIGHTS = [85, 10, 5]
VIN_ALPHABET = "ABCDEFGHJKLMNPRSTUVWXYZ0123456789"


def _vin(rng: random.Random) -> str:
    return "".join(rng.choice(VIN_ALPHABET) for _ in range(17))


def _vehicle_listing(rng: random.Random, org_id: int, year_now: int) -> dict:
    make, model, body, fuel, trans, base = rng.choice(VEHICLE_CATALOG)
    year = rng.randint(year_now - 7, year_now)
    age = year_now - year
    price = max(int(base * (1 - 0.06 * age) * rng.uniform(0.92, 1.08)), 6000)
    condition = "new" if age == 0 and rng.random() < 0.5 else ("certified" if age <= 3 and rng.random() < 0.4 else "used")
    trim = rng.choice(TRIMS)
    vin = _vin(rng)
    return {
        "organization_id": org_id,
        "listing_type": "vehicle",
        "reference": vin,
        "title": f"{year} {make} {model} {trim}",
        "price": price,
        "currency": "USD",
        "status": rng.choices(STATUS_CHOICES, weights=STATUS_WEIGHTS)[0],
        "description": rng.choice(VEHICLE_NOTES),
        "attributes": {
            "make": make,
            "model": model,
            "year": year,
            "trim": trim,
            "vin": vin,
            "body_type": body,
            "fuel_type": fuel,
            "transmission": trans,
            "color": rng.choice(COLORS),
            "mileage": 0 if condition == "new" else int(age * rng.uniform(9000, 14000)),
            "condition": condition,
        },
    }


def _apartment_listing(rng: random.Random, org_id: int, prefix: str, unit_no: str) -> dict:
    beds = rng.choice([0, 1, 1, 2, 2, 3])
    baths = 1 if beds <= 1 else rng.choice([1.5, 2])
    sqft = {0: 450, 1: 650, 2: 950, 3: 1250}[beds] + rng.randint(-40, 60)
    rent = {0: 1400, 1: 1800, 2: 2500, 3: 3300}[beds] + rng.randint(-100, 150)
    kind = "Studio" if beds == 0 else f"{beds}-bedroom"
    return {
        "organization_id": org_id,
        "listing_type": "apartment",
        "reference": f"{prefix}-{unit_no}",
        "title": f"{kind} apartment, unit {unit_no}",
        "price": rent,
        "currency": "USD",
        "status": rng.choices(STATUS_CHOICES, weights=STATUS_WEIGHTS)[0],
        "description": rng.choice(APARTMENT_NOTES),
        "attributes": {
            "bedrooms": beds,
            "bathrooms": baths,
            "sqft": sqft,
            "lease_term": rng.choice(LEASE_TERMS),
            "pet_policy": rng.choice(PET_POLICIES),
            "amenities": rng.choice(AMENITIES),
            "available_from": f"2027-{rng.randint(1, 6):02d}-01",
        },
    }


def seed_vehicles(svc: ListingService, rng: random.Random, per_org: int, counts: dict) -> None:
    year_now = datetime.date.today().year
    for name, city, state, address, phone in DEALERSHIPS:
        org = svc.create_organization(
            {"name": name, "city": city, "state": state, "address": address, "phone": phone}
        )
        for _ in range(per_org):
            listing = svc.create_listing(_vehicle_listing(rng, org.id, year_now))
            _count(counts, listing)
        print(f"  {name} ({city}, {state}): {per_org} vehicles")


def seed_apartments(svc: ListingService, rng: random.Random, per_org: int, counts: dict) -> None:
    for idx, (name, city, state, address, phone) in enumerate(PROPERTIES):
        org = svc.create_organization(
            {"name": name, "city": city, "state": state, "address": address, "phone": phone}
        )
        prefix = f"P{idx + 1}"
        for unit in range(per_org):
            listing = svc.create_listing(_apartment_listing(rng, org.id, prefix, str(101 + unit)))
            _count(counts, listing)
        print(f"  {name} ({city}, {state}): {per_org} units")


def _count(counts: dict, listing: Listing) -> None:
    counts["total"] += 1
    if listing.vector_sync_status != "synced":
        counts["failed"] += 1


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true", help="wipe existing data first")
    parser.add_argument("--dataset", choices=["vehicles", "apartments", "all"], default="all")
    parser.add_argument("--per-org", type=int, default=None, help="listings per organization")
    args = parser.parse_args()

    settings = get_settings()
    engine = create_db_engine(settings.database_url)
    init_db(engine)
    session_factory = make_session_factory(engine)
    vectors = ListingVectorStore(settings.chroma_path, settings.chroma_collection, build_embedder(settings))

    with session_factory() as session:
        existing = session.scalar(select(func.count()).select_from(Organization))
        if existing and not args.force:
            print(f"Database already has {existing} organizations. Re-run with --force to reseed.")
            sys.exit(0)
        if existing:
            listing_ids = list(session.scalars(select(Listing.id)))
            vectors.delete_listings(listing_ids)
            session.execute(delete(Listing))
            session.execute(delete(Organization))
            session.commit()
            print(f"Cleared {existing} organizations and {len(listing_ids)} listings.")

        svc = ListingService(session, vectors)
        rng = random.Random(42)
        counts = {"total": 0, "failed": 0}
        if args.dataset in ("vehicles", "all"):
            seed_vehicles(svc, rng, args.per_org or 6, counts)
        if args.dataset in ("apartments", "all"):
            seed_apartments(svc, rng, args.per_org or 5, counts)

    print(f"Seeded {counts['total']} listings. Vector sync failures: {counts['failed']}.")


if __name__ == "__main__":
    main()
