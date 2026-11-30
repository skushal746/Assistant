from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Organization(Base):
    """Anything that publishes listings: a dealership, a property management company, a shop."""

    __tablename__ = "organizations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    city: Mapped[str] = mapped_column(String(80), nullable=False)
    state: Mapped[str] = mapped_column(String(40), nullable=False)
    address: Mapped[Optional[str]] = mapped_column(String(200))
    phone: Mapped[Optional[str]] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    listings: Mapped[list["Listing"]] = relationship(
        back_populates="organization", cascade="all, delete-orphan", passive_deletes=True
    )


class Listing(Base):
    """
    One thing an organization offers. Core fields are shared by every listing type.
    Type-specific fields (make/model, bedrooms, ...) live in `attributes`, validated by listing_types.py.
    """

    __tablename__ = "listings"
    __table_args__ = (UniqueConstraint("organization_id", "reference", name="uq_listing_org_reference"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    listing_type: Mapped[str] = mapped_column(String(40), nullable=False, default="generic", index=True)
    reference: Mapped[str] = mapped_column(String(64), nullable=False)  # unique per organization
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    price: Mapped[Optional[int]] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="available", index=True)
    description: Mapped[Optional[str]] = mapped_column(Text)
    attributes: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)

    # Sync bookkeeping for the vector index: pending | synced | failed
    vector_sync_status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    vector_synced_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

    organization: Mapped[Organization] = relationship(back_populates="listings")

    @property
    def organization_name(self) -> Optional[str]:
        return self.organization.name if self.organization else None
