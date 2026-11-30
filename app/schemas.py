from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

Status = Literal["available", "reserved", "unavailable"]


class OrganizationIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    city: str = Field(min_length=1, max_length=80)
    state: str = Field(min_length=1, max_length=40)
    address: Optional[str] = Field(default=None, max_length=200)
    phone: Optional[str] = Field(default=None, max_length=32)


class OrganizationUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    city: Optional[str] = Field(default=None, min_length=1, max_length=80)
    state: Optional[str] = Field(default=None, min_length=1, max_length=40)
    address: Optional[str] = Field(default=None, max_length=200)
    phone: Optional[str] = Field(default=None, max_length=32)


class OrganizationOut(OrganizationIn):
    model_config = ConfigDict(from_attributes=True)
    id: int


class ListingIn(BaseModel):
    organization_id: int
    listing_type: str = Field(default="generic", max_length=40)
    reference: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=200)
    price: Optional[int] = Field(default=None, ge=0)
    currency: str = Field(default="USD", min_length=3, max_length=3)
    status: Status = "available"
    description: Optional[str] = None
    attributes: dict[str, Any] = Field(default_factory=dict)


class ListingUpdate(BaseModel):
    organization_id: Optional[int] = None
    listing_type: Optional[str] = Field(default=None, max_length=40)
    reference: Optional[str] = Field(default=None, min_length=1, max_length=64)
    title: Optional[str] = Field(default=None, min_length=1, max_length=200)
    price: Optional[int] = Field(default=None, ge=0)
    currency: Optional[str] = Field(default=None, min_length=3, max_length=3)
    status: Optional[Status] = None
    description: Optional[str] = None
    attributes: Optional[dict[str, Any]] = None


class ListingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    organization_id: int
    organization_name: Optional[str]
    listing_type: str
    reference: str
    title: str
    price: Optional[int]
    currency: str
    status: str
    description: Optional[str]
    attributes: dict[str, Any]
    vector_sync_status: str
    vector_synced_at: Optional[datetime]


class AttributeSpecOut(BaseModel):
    name: str
    label: str
    kind: str
    required: bool
    choices: list[str]


class ListingTypeOut(BaseModel):
    key: str
    label: str
    price_label: str
    attributes: list[AttributeSpecOut]


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    organization_id: Optional[int] = None
    listing_type: Optional[str] = None
    max_price: Optional[int] = Field(default=None, ge=0)


class SourceOut(BaseModel):
    listing_id: int
    title: str
    listing_type: str
    organization: str
    price: Optional[int]
    currency: str
    status: str


class ChatResponse(BaseModel):
    answer: str
    sources: list[SourceOut]


class VoiceChatResponse(ChatResponse):
    transcript: str


class TTSRequest(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
