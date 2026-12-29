"""What the API answers. These models are the contract in openapi.json."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

Operation = Literal["sale", "rent"]
Level = Literal["city", "localidad", "barrio"]


class Nearest(BaseModel):
    name: str | None
    distance_m: int


class Listing(BaseModel):
    """The columns of listings.parquet in the release files (FR-23)."""

    listing_id: str
    property_id: str | None = Field(description="Shared by adverts of one home")
    dataset: str
    source: str
    external_id: str
    url: str | None
    project_code: str | None
    property_type: str
    sale_price_cop: int | None
    rent_price_cop: int | None = Field(description="Monthly")
    admin_fee_cop: int | None
    area_m2: float | None
    private_area_m2: float | None
    bedrooms: int | None
    bathrooms: int | None
    parking_spaces: int | None
    floor: int | None
    stratum: int | None
    age_min_years: int | None
    age_max_years: int | None
    build_status: str | None
    is_remodelled: bool | None
    address: str | None
    latitude: float | None
    longitude: float | None
    geo_precision: str
    portal_zone: str | None
    localidad_code: str | None
    localidad: str | None
    barrio_code: str | None
    barrio: str | None
    amenities: list[str]
    nearby: dict[str, Nearest]
    attributes: dict[str, int | float | str | bool]
    first_seen_at: datetime
    last_seen_at: datetime
    is_active: bool
    quality_flags: list[str]
    data_conflicts: list[str] = Field(
        description="Fields our sources disagree about; check them in the advert"
    )


class Price(BaseModel):
    operation: Operation
    observed_at: datetime
    price_cop: int | None = Field(description="Null: the portal stopped showing it")


class ListingDetail(Listing):
    price_history: list[Price]


class ListingPage(BaseModel):
    release: str
    data: list[Listing]
    next_cursor: str | None = Field(description="Pass as `cursor` for the next page")


class ListingResponse(BaseModel):
    release: str
    data: ListingDetail


class Figures(BaseModel):
    """Prices of one zone. Null when the sample is too small."""

    release: str = Field(description="The release these figures were built in")
    level: Level
    code: str
    name: str | None
    operation: Operation
    stratum: int = Field(description="0: all strata")
    sample_size: int = Field(description="Properties counted")
    median_price_cop: int | None
    median_price_m2_cop: int | None
    p25_price_m2_cop: int | None
    p75_price_m2_cop: int | None
    status: Literal["ok", "small_sample"]


class MarketResponse(BaseModel):
    release: str
    data: list[Figures]


class ZoneProperties(BaseModel):
    code: str
    name: str | None
    sale_median_price_m2_cop: int | None
    sale_sample_size: int
    sale_status: str
    rent_median_price_m2_cop: int | None
    rent_sample_size: int
    rent_status: str


class Zone(BaseModel):
    type: Literal["Feature"] = "Feature"
    geometry: dict[str, object]
    properties: ZoneProperties


class ZoneCollection(BaseModel):
    """GeoJSON, enough to draw the price map."""

    type: Literal["FeatureCollection"] = "FeatureCollection"
    release: str
    features: list[Zone]


class ReleaseFile(BaseModel):
    name: str
    size: int
    sha256: str
    url: str


class Release(BaseModel):
    name: str
    built_at: datetime
    licence: str
    flag_rules_version: str | None
    is_current: bool
    files: list[ReleaseFile]


class ReleaseList(BaseModel):
    release: str
    data: list[Release]


class Health(BaseModel):
    status: Literal["healthy", "unhealthy"]
    release: str | None


class Error(BaseModel):
    detail: str
