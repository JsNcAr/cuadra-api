"""
The one shape every source is parsed into (FR-10, FR-11).

One value per field, with a fixed type and unit. None means the portal did not
say. Money is whole pesos, areas are square metres.
"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Operation = Literal["sale", "rent"]
BuildStatus = Literal["new", "used", "under_construction", "off_plan"]


class ListingRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    external_id: str = Field(min_length=1)
    url: str | None = None
    property_type: Literal["apartment", "house"] = "apartment"
    project_code: str | None = None
    # Price by operation. A None price is an offer whose price is hidden.
    offers: dict[Operation, int | None] = Field(min_length=1)

    area_m2: float | None = Field(default=None, gt=0)
    private_area_m2: float | None = Field(default=None, gt=0)
    bedrooms: int | None = Field(default=None, ge=0, le=50)
    bathrooms: int | None = Field(default=None, ge=1, le=50)
    parking_spaces: int | None = Field(default=None, ge=0, le=50)
    floor: int | None = Field(default=None, ge=1, le=100)
    stratum: int | None = Field(default=None, ge=1, le=6)
    admin_fee_cop: int | None = Field(default=None, gt=0)
    # Inclusive years; an open upper end means "more than".
    age_min_years: int | None = Field(default=None, ge=0)
    age_max_years: int | None = Field(default=None, ge=0)
    build_status: BuildStatus | None = None
    is_remodelled: bool | None = None

    address: str | None = None
    address_hidden: bool = False
    portal_zone: str | None = None
    portal_barrio: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    geo_approximate: bool = False

    amenities: frozenset[str] = frozenset()
    attributes: dict[str, int | float | str | bool] = {}

    source_created_at: datetime | None = None
    source_updated_at: datetime | None = None

    # Private: never published.
    title: str | None = None
    description: str | None = None
    publisher_name: str | None = None
    images: tuple[str, ...] = ()

    def merged(self, other: "ListingRecord") -> "ListingRecord":
        """The same listing seen again in a run: keep every offer."""
        return self.model_copy(update={"offers": {**other.offers, **self.offers}})
