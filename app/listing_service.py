import logging
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.listing_types import clean_attributes
from app.models import Listing, Organization
from app.vector_store import ListingVectorStore

log = logging.getLogger(__name__)


class NotFoundError(Exception):
    pass


class ListingService:
    """
    All writes follow the same flow:
      1. Commit the change to MySQL (source of truth).
      2. Upsert (or delete) the matching vector in ChromaDB.
      3. Record the outcome in listings.vector_sync_status ('synced' | 'failed').

    If step 2 fails, the MySQL change is kept and the row is marked 'failed'. POST /api/sync/resync
    retries it. The assistant re-reads every hit from MySQL, so stale vectors can't leak wrong data.
    """

    def __init__(self, session: Session, vectors: ListingVectorStore):
        self.session = session
        self.vectors = vectors

    # ---------- organizations ----------

    def list_organizations(self) -> list[Organization]:
        return list(self.session.scalars(select(Organization).order_by(Organization.name)))

    def get_organization(self, organization_id: int) -> Organization:
        org = self.session.get(Organization, organization_id)
        if org is None:
            raise NotFoundError(f"Organization {organization_id} not found")
        return org

    def create_organization(self, data: dict[str, Any]) -> Organization:
        org = Organization(**data)
        self.session.add(org)
        self.session.commit()
        return org

    def update_organization(self, organization_id: int, changes: dict[str, Any]) -> Organization:
        org = self.get_organization(organization_id)
        for key, value in changes.items():
            setattr(org, key, value)
        self.session.commit()
        # Listing documents embed the organization's name and location, so re-index them.
        for listing in org.listings:
            self._index(listing)
        return org

    def delete_organization(self, organization_id: int) -> None:
        org = self.get_organization(organization_id)
        listing_ids = [listing.id for listing in org.listings]
        self.session.delete(org)
        self.session.commit()
        self._remove_vectors(listing_ids)

    # ---------- listings ----------

    def list_listings(
        self,
        organization_id: int | None = None,
        listing_type: str | None = None,
        status: str | None = None,
        q: str | None = None,
    ) -> list[Listing]:
        stmt = select(Listing).order_by(Listing.organization_id, Listing.listing_type, Listing.title)
        if organization_id is not None:
            stmt = stmt.where(Listing.organization_id == organization_id)
        if listing_type:
            stmt = stmt.where(Listing.listing_type == listing_type)
        if status:
            stmt = stmt.where(Listing.status == status)
        if q:
            pattern = f"%{q}%"
            stmt = stmt.where(or_(Listing.title.ilike(pattern), Listing.reference.ilike(pattern)))
        return list(self.session.scalars(stmt))

    def get_listing(self, listing_id: int) -> Listing:
        listing = self.session.get(Listing, listing_id)
        if listing is None:
            raise NotFoundError(f"Listing {listing_id} not found")
        return listing

    def create_listing(self, data: dict[str, Any]) -> Listing:
        self.get_organization(data["organization_id"])  # raises NotFoundError
        data["attributes"] = clean_attributes(data["listing_type"], data.get("attributes"))
        listing = Listing(**data, vector_sync_status="pending")
        self.session.add(listing)
        self.session.commit()
        return self._index(listing)

    def update_listing(self, listing_id: int, changes: dict[str, Any]) -> Listing:
        listing = self.get_listing(listing_id)
        if "organization_id" in changes:
            self.get_organization(changes["organization_id"])
        if "listing_type" in changes or "attributes" in changes:
            new_type = changes.get("listing_type", listing.listing_type)
            changes["attributes"] = clean_attributes(new_type, changes.get("attributes", listing.attributes))
        for key, value in changes.items():
            setattr(listing, key, value)
        self.session.commit()
        return self._index(listing)

    def delete_listing(self, listing_id: int) -> None:
        listing = self.get_listing(listing_id)
        listing_pk = listing.id
        self.session.delete(listing)
        self.session.commit()
        self._remove_vectors([listing_pk])

    # ---------- sync ----------

    def sync_summary(self) -> dict[str, int]:
        rows = self.session.execute(
            select(Listing.vector_sync_status, func.count()).group_by(Listing.vector_sync_status)
        ).all()
        summary = {"pending": 0, "synced": 0, "failed": 0}
        summary.update({status: count for status, count in rows})
        summary["vector_index_count"] = self.vectors.count()
        return summary

    def resync_all(self) -> dict[str, int]:
        """Re-index every listing from MySQL. Use after a vector-store outage or an embedding model change."""
        listings = list(self.session.scalars(select(Listing)))
        synced = failed = 0
        for listing in listings:
            self._index(listing)
            if listing.vector_sync_status == "synced":
                synced += 1
            else:
                failed += 1
        return {"total": len(listings), "synced": synced, "failed": failed}

    # ---------- internals ----------

    def _index(self, listing: Listing) -> Listing:
        try:
            self.vectors.upsert_listing(listing)
            listing.vector_sync_status = "synced"
            listing.vector_synced_at = datetime.now(timezone.utc)
        except Exception:
            log.exception("Vector indexing failed for listing %s", listing.id)
            listing.vector_sync_status = "failed"
        self.session.commit()
        return listing

    def _remove_vectors(self, listing_ids: list[int]) -> None:
        try:
            self.vectors.delete_listings(listing_ids)
        except Exception:
            # The row is already gone from MySQL. A leftover vector is filtered out at query time.
            log.exception("Vector delete failed for listings %s", listing_ids)
