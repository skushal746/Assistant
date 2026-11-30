"""
Listing types describe the extra attributes each kind of listing carries.

Adding a new vertical (hotels, jobs, equipment rentals, ...) means adding one entry to
LISTING_TYPES. Nothing else in the pipeline changes: the storage, the vector index, the
admin UI form and the assistant prompt all read from these definitions.
"""

from dataclasses import dataclass


class ValidationError(ValueError):
    """Raised when a listing's attributes don't match its listing type."""


@dataclass(frozen=True)
class AttributeSpec:
    name: str
    label: str
    kind: str = "text"  # text | long | number | choice
    required: bool = False
    choices: tuple[str, ...] = ()


@dataclass(frozen=True)
class ListingType:
    key: str
    label: str
    price_label: str
    attributes: tuple[AttributeSpec, ...] = ()


_TYPES = (
    ListingType("generic", "Listing", "Price"),
    ListingType(
        "vehicle",
        "Vehicle",
        "Price",
        (
            AttributeSpec("make", "Make", required=True),
            AttributeSpec("model", "Model", required=True),
            AttributeSpec("year", "Year", kind="number", required=True),
            AttributeSpec("trim", "Trim"),
            AttributeSpec("vin", "VIN"),
            AttributeSpec("body_type", "Body type"),
            AttributeSpec("fuel_type", "Fuel", kind="choice", choices=("gasoline", "diesel", "hybrid", "electric")),
            AttributeSpec("transmission", "Transmission", kind="choice", choices=("automatic", "manual", "cvt")),
            AttributeSpec("color", "Color"),
            AttributeSpec("mileage", "Mileage", kind="number"),
            AttributeSpec("condition", "Condition", kind="choice", choices=("new", "used", "certified")),
        ),
    ),
    ListingType(
        "apartment",
        "Apartment",
        "Monthly rent",
        (
            AttributeSpec("bedrooms", "Bedrooms", kind="number", required=True),
            AttributeSpec("bathrooms", "Bathrooms", kind="number"),
            AttributeSpec("sqft", "Square feet", kind="number"),
            AttributeSpec(
                "lease_term",
                "Lease term",
                kind="choice",
                choices=("month-to-month", "6 months", "12 months", "18 months"),
            ),
            AttributeSpec("pet_policy", "Pet policy", kind="long"),
            AttributeSpec("amenities", "Amenities", kind="long"),
            AttributeSpec("available_from", "Available from"),
        ),
    ),
)

LISTING_TYPES: dict[str, ListingType] = {t.key: t for t in _TYPES}


def get_listing_type(key: str) -> ListingType:
    try:
        return LISTING_TYPES[key]
    except KeyError:
        known = ", ".join(LISTING_TYPES)
        raise ValidationError(f"Unknown listing type '{key}'. Known types: {known}") from None


def clean_attributes(type_key: str, attributes: dict | None) -> dict:
    """Validate attributes against the listing type and return them with numbers coerced."""
    listing_type = get_listing_type(type_key)
    attributes = dict(attributes or {})
    known = {spec.name: spec for spec in listing_type.attributes}

    errors = [f"Unknown attribute '{name}' for type '{type_key}'" for name in attributes if name not in known]
    cleaned: dict = {}
    for spec in listing_type.attributes:
        raw = attributes.get(spec.name)
        if raw is None or (isinstance(raw, str) and raw.strip() == ""):
            if spec.required:
                errors.append(f"{spec.label} is required")
            continue
        if spec.kind == "number":
            try:
                number = float(raw)
            except (TypeError, ValueError):
                errors.append(f"{spec.label} must be a number")
                continue
            cleaned[spec.name] = int(number) if number.is_integer() else number
        elif spec.kind == "choice":
            value = str(raw)
            if value not in spec.choices:
                errors.append(f"{spec.label} must be one of: {', '.join(spec.choices)}")
                continue
            cleaned[spec.name] = value
        else:
            cleaned[spec.name] = str(raw).strip()

    if errors:
        raise ValidationError("; ".join(errors))
    return cleaned
