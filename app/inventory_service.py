import logging
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models import Dealership, Vehicle
from app.vector_store import VehicleVectorStore

log = logging.getLogger(__name__)


class NotFoundError(Exception):
    pass


class InventoryService:
    """
    All writes follow the same flow:
      1. Commit the change to MySQL (source of truth).
      2. Upsert/delete the matching vector in ChromaDB.
      3. Record the outcome in vehicles.vector_sync_status ('synced' | 'failed').

    If step 2 fails, the RDBMS change is kept and the row is marked 'failed'; POST /api/sync/resync
    retries it. The assistant re-reads every hit from MySQL, so stale vectors can't leak wrong data.
    """

    def __init__(self, session: Session, vectors: VehicleVectorStore):
        self.session = session
        self.vectors = vectors

    # ---------- dealerships ----------

    def list_dealerships(self) -> list[Dealership]:
        return list(self.session.scalars(select(Dealership).order_by(Dealership.name)))

    def get_dealership(self, dealership_id: int) -> Dealership:
        dealer = self.session.get(Dealership, dealership_id)
        if dealer is None:
            raise NotFoundError(f"Dealership {dealership_id} not found")
        return dealer

    def create_dealership(self, data: dict[str, Any]) -> Dealership:
        dealer = Dealership(**data)
        self.session.add(dealer)
        self.session.commit()
        return dealer

    def update_dealership(self, dealership_id: int, changes: dict[str, Any]) -> Dealership:
        dealer = self.get_dealership(dealership_id)
        for key, value in changes.items():
            setattr(dealer, key, value)
        self.session.commit()
        # Vehicle documents embed the dealership name/city, so re-index its vehicles.
        for vehicle in dealer.vehicles:
            self._index(vehicle)
        return dealer

    def delete_dealership(self, dealership_id: int) -> None:
        dealer = self.get_dealership(dealership_id)
        vehicle_ids = [v.id for v in dealer.vehicles]
        self.session.delete(dealer)
        self.session.commit()
        self._remove_vectors(vehicle_ids)

    # ---------- vehicles ----------

    def list_vehicles(
        self,
        dealership_id: Optional[int] = None,
        status: Optional[str] = None,
        q: Optional[str] = None,
    ) -> list[Vehicle]:
        stmt = select(Vehicle).order_by(Vehicle.dealership_id, Vehicle.make, Vehicle.model, Vehicle.year)
        if dealership_id is not None:
            stmt = stmt.where(Vehicle.dealership_id == dealership_id)
        if status:
            stmt = stmt.where(Vehicle.status == status)
        if q:
            pattern = f"%{q}%"
            stmt = stmt.where(
                or_(Vehicle.make.ilike(pattern), Vehicle.model.ilike(pattern), Vehicle.vin.ilike(pattern))
            )
        return list(self.session.scalars(stmt))

    def get_vehicle(self, vehicle_id: int) -> Vehicle:
        vehicle = self.session.get(Vehicle, vehicle_id)
        if vehicle is None:
            raise NotFoundError(f"Vehicle {vehicle_id} not found")
        return vehicle

    def create_vehicle(self, data: dict[str, Any]) -> Vehicle:
        self.get_dealership(data["dealership_id"])  # raises NotFoundError if missing
        vehicle = Vehicle(**data, vector_sync_status="pending")
        self.session.add(vehicle)
        self.session.commit()
        return self._index(vehicle)

    def update_vehicle(self, vehicle_id: int, changes: dict[str, Any]) -> Vehicle:
        vehicle = self.get_vehicle(vehicle_id)
        if "dealership_id" in changes:
            self.get_dealership(changes["dealership_id"])
        for key, value in changes.items():
            setattr(vehicle, key, value)
        self.session.commit()
        return self._index(vehicle)

    def delete_vehicle(self, vehicle_id: int) -> None:
        vehicle = self.get_vehicle(vehicle_id)
        self.session.delete(vehicle)
        self.session.commit()
        self._remove_vectors([vehicle_id])

    # ---------- sync ----------

    def sync_summary(self) -> dict[str, int]:
        rows = self.session.execute(
            select(Vehicle.vector_sync_status, func.count()).group_by(Vehicle.vector_sync_status)
        ).all()
        summary = {"pending": 0, "synced": 0, "failed": 0}
        summary.update({status: count for status, count in rows})
        summary["vector_index_count"] = self.vectors.count()
        return summary

    def resync_all(self) -> dict[str, int]:
        """Re-index every vehicle from MySQL. Use after a vector-store outage or a model change."""
        vehicles = list(self.session.scalars(select(Vehicle)))
        synced = failed = 0
        for vehicle in vehicles:
            self._index(vehicle)
            if vehicle.vector_sync_status == "synced":
                synced += 1
            else:
                failed += 1
        return {"total": len(vehicles), "synced": synced, "failed": failed}

    # ---------- internals ----------

    def _index(self, vehicle: Vehicle) -> Vehicle:
        try:
            self.vectors.upsert_vehicle(vehicle)
            vehicle.vector_sync_status = "synced"
            vehicle.vector_synced_at = datetime.now(timezone.utc)
        except Exception:
            log.exception("Vector indexing failed for vehicle %s", vehicle.id)
            vehicle.vector_sync_status = "failed"
        self.session.commit()
        return vehicle

    def _remove_vectors(self, vehicle_ids: list[int]) -> None:
        try:
            self.vectors.delete_vehicles(vehicle_ids)
        except Exception:
            # The row is already gone from MySQL. A leftover vector is filtered out at query time.
            log.exception("Vector delete failed for vehicles %s", vehicle_ids)
