from app.inventory_service import NotFoundError
from app.models import Vehicle
from tests.conftest import vehicle_payload


def test_create_vehicle_writes_both_stores(svc, vectors, dealers):
    a, _ = dealers
    v = svc.create_vehicle(vehicle_payload(a.id, "1HGCM82633A000001"))

    assert v.id is not None
    assert v.vector_sync_status == "synced"
    assert vectors.count() == 1
    hits = vectors.search("Toyota Camry", top_k=5)
    assert [h.vehicle_id for h in hits] == [v.id]


def test_update_reindexes_and_respects_status(svc, vectors, dealers):
    a, _ = dealers
    v = svc.create_vehicle(vehicle_payload(a.id, "1HGCM82633A000002"))
    svc.update_vehicle(v.id, {"status": "sold"})

    # Still in the index (one document per vehicle), but excluded from available-only search.
    assert vectors.count() == 1
    assert vectors.search("Toyota Camry", top_k=5) == []


def test_price_filter_and_dealership_filter(svc, vectors, dealers):
    a, b = dealers
    cheap = svc.create_vehicle(vehicle_payload(a.id, "1HGCM82633A000003", price_usd=15000))
    svc.create_vehicle(vehicle_payload(a.id, "1HGCM82633A000004", price_usd=40000))
    svc.create_vehicle(vehicle_payload(b.id, "1HGCM82633A000005", price_usd=15000))

    hits = vectors.search("Toyota Camry", top_k=10, dealership_id=a.id, max_price_usd=20000)
    assert [h.vehicle_id for h in hits] == [cheap.id]


def test_delete_vehicle_removes_vector(svc, vectors, dealers):
    a, _ = dealers
    v = svc.create_vehicle(vehicle_payload(a.id, "1HGCM82633A000006"))
    svc.delete_vehicle(v.id)
    assert vectors.count() == 0


def test_delete_dealership_removes_its_vectors(svc, vectors, dealers, session):
    a, b = dealers
    svc.create_vehicle(vehicle_payload(a.id, "1HGCM82633A000007"))
    svc.create_vehicle(vehicle_payload(a.id, "1HGCM82633A000008"))
    keep = svc.create_vehicle(vehicle_payload(b.id, "1HGCM82633A000009"))

    svc.delete_dealership(a.id)

    assert session.query(Vehicle).count() == 1
    assert vectors.count() == 1
    assert [h.vehicle_id for h in vectors.search("Toyota Camry", top_k=5)] == [keep.id]


def test_vector_failure_keeps_sql_row_and_marks_failed(svc, vectors, dealers, monkeypatch):
    a, _ = dealers

    def boom(vehicle):
        raise RuntimeError("chroma is down")

    monkeypatch.setattr(vectors, "upsert_vehicle", boom)
    v = svc.create_vehicle(vehicle_payload(a.id, "1HGCM82633A000010"))

    assert v.id is not None  # MySQL write kept
    assert v.vector_sync_status == "failed"
    assert svc.sync_summary()["failed"] == 1


def test_resync_repairs_failed_rows(svc, vectors, dealers, monkeypatch):
    a, _ = dealers
    original = vectors.upsert_vehicle
    monkeypatch.setattr(vectors, "upsert_vehicle", lambda v: (_ for _ in ()).throw(RuntimeError("down")))
    v = svc.create_vehicle(vehicle_payload(a.id, "1HGCM82633A000011"))
    assert v.vector_sync_status == "failed"

    monkeypatch.setattr(vectors, "upsert_vehicle", original)
    result = svc.resync_all()
    assert result == {"total": 1, "synced": 1, "failed": 0}
    assert vectors.count() == 1


def test_create_vehicle_unknown_dealership(svc):
    try:
        svc.create_vehicle(vehicle_payload(999, "1HGCM82633A000012"))
    except NotFoundError:
        return
    raise AssertionError("expected NotFoundError")
