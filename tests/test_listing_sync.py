import pytest

from app.listing_service import NotFoundError
from app.listing_types import ValidationError
from app.models import Listing
from tests.conftest import apartment_payload, vehicle_payload


def test_create_listing_writes_both_stores(svc, vectors, orgs):
    a, _ = orgs
    listing = svc.create_listing(vehicle_payload(a.id, "VIN00000000000001"))

    assert listing.id is not None
    assert listing.vector_sync_status == "synced"
    assert vectors.count() == 1
    assert [h.listing_id for h in vectors.search("Toyota Camry", top_k=5)] == [listing.id]


def test_status_change_hides_from_search(svc, vectors, orgs):
    a, _ = orgs
    listing = svc.create_listing(vehicle_payload(a.id, "VIN00000000000002"))
    svc.update_listing(listing.id, {"status": "unavailable"})

    # Still indexed (one document per listing), but excluded from available-only search.
    assert vectors.count() == 1
    assert vectors.search("Toyota Camry", top_k=5) == []


def test_filters_by_organization_type_and_price(svc, vectors, orgs):
    a, b = orgs
    cheap = svc.create_listing(vehicle_payload(a.id, "VIN00000000000003", price=15000))
    svc.create_listing(vehicle_payload(a.id, "VIN00000000000004", price=40000))
    svc.create_listing(vehicle_payload(b.id, "VIN00000000000005", price=15000))
    svc.create_listing(apartment_payload(a.id, "UNIT-A1", price=15000))

    hits = vectors.search("anything", top_k=10, organization_id=a.id, listing_type="vehicle", max_price=20000)
    assert [h.listing_id for h in hits] == [cheap.id]


def test_delete_listing_removes_vector(svc, vectors, orgs):
    a, _ = orgs
    listing = svc.create_listing(vehicle_payload(a.id, "VIN00000000000006"))
    svc.delete_listing(listing.id)
    assert vectors.count() == 0


def test_delete_organization_removes_its_vectors(svc, vectors, orgs, session):
    a, b = orgs
    svc.create_listing(vehicle_payload(a.id, "VIN00000000000007"))
    svc.create_listing(apartment_payload(a.id, "UNIT-B1"))
    keep = svc.create_listing(vehicle_payload(b.id, "VIN00000000000008"))

    svc.delete_organization(a.id)

    assert session.query(Listing).count() == 1
    assert vectors.count() == 1
    assert [h.listing_id for h in vectors.search("Toyota Camry", top_k=5)] == [keep.id]


def test_vector_failure_keeps_sql_row_and_marks_failed(svc, vectors, orgs, monkeypatch):
    a, _ = orgs

    def boom(listing):
        raise RuntimeError("chroma is down")

    monkeypatch.setattr(vectors, "upsert_listing", boom)
    listing = svc.create_listing(vehicle_payload(a.id, "VIN00000000000009"))

    assert listing.id is not None  # MySQL write kept
    assert listing.vector_sync_status == "failed"
    assert svc.sync_summary()["failed"] == 1


def test_resync_repairs_failed_rows(svc, vectors, orgs, monkeypatch):
    a, _ = orgs
    original = vectors.upsert_listing
    monkeypatch.setattr(vectors, "upsert_listing", lambda listing: (_ for _ in ()).throw(RuntimeError("down")))
    listing = svc.create_listing(vehicle_payload(a.id, "VIN00000000000010"))
    assert listing.vector_sync_status == "failed"

    monkeypatch.setattr(vectors, "upsert_listing", original)
    assert svc.resync_all() == {"total": 1, "synced": 1, "failed": 0}
    assert vectors.count() == 1


def test_unknown_organization_raises(svc):
    with pytest.raises(NotFoundError):
        svc.create_listing(vehicle_payload(999, "VIN00000000000011"))


def test_apartment_is_searchable_and_separate_from_vehicles(svc, vectors, orgs):
    a, _ = orgs
    unit = svc.create_listing(apartment_payload(a.id, "UNIT-C1"))

    hits = vectors.search("two bedroom apartment", top_k=5, listing_type="apartment")
    assert [h.listing_id for h in hits] == [unit.id]
    assert vectors.search("two bedroom apartment", top_k=5, listing_type="vehicle") == []


def test_apartment_requires_bedrooms(svc, orgs):
    a, _ = orgs
    payload = apartment_payload(a.id, "UNIT-D1", attributes={"bathrooms": 1})
    with pytest.raises(ValidationError, match="Bedrooms is required"):
        svc.create_listing(payload)


def test_unknown_attribute_is_rejected(svc, orgs):
    a, _ = orgs
    payload = apartment_payload(a.id, "UNIT-E1", attributes={"bedrooms": 1, "horsepower": 300})
    with pytest.raises(ValidationError, match="Unknown attribute 'horsepower'"):
        svc.create_listing(payload)


def test_choice_attribute_is_validated(svc, orgs):
    a, _ = orgs
    payload = apartment_payload(a.id, "UNIT-F1", attributes={"bedrooms": 1, "lease_term": "99 years"})
    with pytest.raises(ValidationError, match="Lease term must be one of"):
        svc.create_listing(payload)


def test_unknown_listing_type_is_rejected(svc, orgs):
    a, _ = orgs
    with pytest.raises(ValidationError, match="Unknown listing type 'boat'"):
        svc.create_listing(vehicle_payload(a.id, "BOAT-1", listing_type="boat"))


def test_changing_type_revalidates_attributes(svc, orgs):
    a, _ = orgs
    listing = svc.create_listing(vehicle_payload(a.id, "VIN00000000000012"))
    # Vehicle attributes (make, model, ...) are not valid for an apartment.
    with pytest.raises(ValidationError, match="Unknown attribute"):
        svc.update_listing(listing.id, {"listing_type": "apartment"})


def test_numeric_attributes_are_coerced(svc, orgs):
    a, _ = orgs
    listing = svc.create_listing(apartment_payload(a.id, "UNIT-G1", attributes={"bedrooms": "2", "sqft": "850.0"}))
    assert listing.attributes["bedrooms"] == 2
    assert listing.attributes["sqft"] == 850
