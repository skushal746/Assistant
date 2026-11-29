from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Dealership(Base):
    __tablename__ = "dealerships"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    city: Mapped[str] = mapped_column(String(80), nullable=False)
    state: Mapped[str] = mapped_column(String(40), nullable=False)
    address: Mapped[Optional[str]] = mapped_column(String(200))
    phone: Mapped[Optional[str]] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    vehicles: Mapped[list["Vehicle"]] = relationship(
        back_populates="dealership", cascade="all, delete-orphan", passive_deletes=True
    )


class Vehicle(Base):
    __tablename__ = "vehicles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dealership_id: Mapped[int] = mapped_column(
        ForeignKey("dealerships.id", ondelete="CASCADE"), nullable=False, index=True
    )
    vin: Mapped[str] = mapped_column(String(17), nullable=False, unique=True)
    make: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    model: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    year: Mapped[int] = mapped_column(Integer, nullable=False)
    trim: Mapped[Optional[str]] = mapped_column(String(60))
    body_type: Mapped[str] = mapped_column(String(30), default="sedan")
    fuel_type: Mapped[str] = mapped_column(String(20), default="gasoline")
    transmission: Mapped[str] = mapped_column(String(20), default="automatic")
    color: Mapped[Optional[str]] = mapped_column(String(30))
    mileage: Mapped[int] = mapped_column(Integer, default=0)
    price_usd: Mapped[int] = mapped_column(Integer, nullable=False)
    condition: Mapped[str] = mapped_column(String(20), default="used")
    status: Mapped[str] = mapped_column(String(20), default="available", index=True)
    description: Mapped[Optional[str]] = mapped_column(Text)

    # Sync bookkeeping for the vector index: pending | synced | failed
    vector_sync_status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    vector_synced_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

    dealership: Mapped[Dealership] = relationship(back_populates="vehicles")

    @property
    def dealership_name(self) -> Optional[str]:
        return self.dealership.name if self.dealership else None
