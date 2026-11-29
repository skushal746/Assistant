from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class DealershipIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    city: str = Field(min_length=1, max_length=80)
    state: str = Field(min_length=1, max_length=40)
    address: Optional[str] = Field(default=None, max_length=200)
    phone: Optional[str] = Field(default=None, max_length=32)


class DealershipUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    city: Optional[str] = Field(default=None, min_length=1, max_length=80)
    state: Optional[str] = Field(default=None, min_length=1, max_length=40)
    address: Optional[str] = Field(default=None, max_length=200)
    phone: Optional[str] = Field(default=None, max_length=32)


class DealershipOut(DealershipIn):
    model_config = ConfigDict(from_attributes=True)
    id: int


class VehicleIn(BaseModel):
    dealership_id: int
    vin: str = Field(min_length=11, max_length=17)
    make: str = Field(min_length=1, max_length=60)
    model: str = Field(min_length=1, max_length=60)
    year: int = Field(ge=1950, le=2100)
    trim: Optional[str] = Field(default=None, max_length=60)
    body_type: str = Field(default="sedan", max_length=30)
    fuel_type: str = Field(default="gasoline", max_length=20)
    transmission: str = Field(default="automatic", max_length=20)
    color: Optional[str] = Field(default=None, max_length=30)
    mileage: int = Field(default=0, ge=0)
    price_usd: int = Field(ge=0)
    condition: Literal["new", "used", "certified"] = "used"
    status: Literal["available", "reserved", "sold"] = "available"
    description: Optional[str] = None


class VehicleUpdate(BaseModel):
    dealership_id: Optional[int] = None
    vin: Optional[str] = Field(default=None, min_length=11, max_length=17)
    make: Optional[str] = Field(default=None, min_length=1, max_length=60)
    model: Optional[str] = Field(default=None, min_length=1, max_length=60)
    year: Optional[int] = Field(default=None, ge=1950, le=2100)
    trim: Optional[str] = Field(default=None, max_length=60)
    body_type: Optional[str] = Field(default=None, max_length=30)
    fuel_type: Optional[str] = Field(default=None, max_length=20)
    transmission: Optional[str] = Field(default=None, max_length=20)
    color: Optional[str] = Field(default=None, max_length=30)
    mileage: Optional[int] = Field(default=None, ge=0)
    price_usd: Optional[int] = Field(default=None, ge=0)
    condition: Optional[Literal["new", "used", "certified"]] = None
    status: Optional[Literal["available", "reserved", "sold"]] = None
    description: Optional[str] = None


class VehicleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    dealership_id: int
    dealership_name: Optional[str]
    vin: str
    make: str
    model: str
    year: int
    trim: Optional[str]
    body_type: str
    fuel_type: str
    transmission: str
    color: Optional[str]
    mileage: int
    price_usd: int
    condition: str
    status: str
    description: Optional[str]
    vector_sync_status: str
    vector_synced_at: Optional[datetime]


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    dealership_id: Optional[int] = None
    max_price_usd: Optional[int] = Field(default=None, ge=0)


class SourceOut(BaseModel):
    vehicle_id: int
    title: str
    dealership: str
    price_usd: int
    status: str


class ChatResponse(BaseModel):
    answer: str
    sources: list[SourceOut]


class VoiceChatResponse(ChatResponse):
    transcript: str


class TTSRequest(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
