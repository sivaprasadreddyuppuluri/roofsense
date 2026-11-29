"""Domain models: RoofSense's own view of the data, independent of Google's JSON format."""

from datetime import date
from enum import StrEnum

from pydantic import BaseModel, Field, model_validator


class GeocodedAddress(BaseModel):
    formatted_address: str
    country_code: str | None
    latitude: float
    longitude: float
    # ROOFTOP is precise; APPROXIMATE etc. may point at the wrong building.
    location_type: str


class AddressSuggestion(BaseModel):
    """An address Google suggests while the homeowner types."""

    place_id: str
    text: str


class LatLng(BaseModel):
    latitude: float
    longitude: float


class Bounds(BaseModel):
    """A rectangle on the map: south-west and north-east corners."""

    sw: LatLng
    ne: LatLng


class RoofSegment(BaseModel):
    pitch_degrees: float | None = Field(ge=0, le=90)
    # Compass bearing the roof faces: 0 = north, 90 = east, 180 = south.
    azimuth_degrees: float | None = Field(ge=0, le=360)
    area_m2: float = Field(ge=0)
    center: LatLng | None = None
    bounding_box: Bounds | None = None


class BuildingInsights(BaseModel):
    id: str  # Google's building resource name, e.g. "buildings/ChIJ..."
    center: LatLng
    bounding_box: Bounds | None
    imagery_quality: str
    imagery_date: date | None
    whole_roof_area_m2: float | None
    segments: list[RoofSegment]


class FaceSource(StrEnum):
    GOOGLE = "Google"
    EDITED = "edited"
    MANUAL = "added by you"
    DRAWN = "drawn by you"


class RoofFace(BaseModel):
    """A roof face as confirmed by the homeowner, remembering Google's original values."""

    pitch_degrees: float | None = Field(default=None, ge=0, le=90)
    azimuth_degrees: float | None = Field(default=None, ge=0, le=360)
    area_m2: float = Field(gt=0)
    original: RoofSegment | None = None  # None: added by the homeowner
    drawn: bool = False  # derived from an outline the homeowner drew on the map
    position: LatLng | None = None  # map position for faces not from Google
    # One of Google's faces the homeowner says isn't theirs: shown, not counted or sent.
    excluded: bool = False

    @property
    def source(self) -> FaceSource:
        if self.original is None:
            return FaceSource.DRAWN if self.drawn else FaceSource.MANUAL
        o = self.original
        unchanged = (self.pitch_degrees, self.azimuth_degrees, self.area_m2) == (
            o.pitch_degrees,
            o.azimuth_degrees,
            o.area_m2,
        )
        return FaceSource.GOOGLE if unchanged else FaceSource.EDITED

    @property
    def center(self) -> LatLng | None:
        """Where to draw the face on the map, if known."""
        return self.original.center if self.original else self.position


class SelectedRoof(BaseModel):
    """A roof the homeowner added: clicked (Google's untouched data) or drawn."""

    faces: list[RoofFace]
    building: BuildingInsights | None = None  # None: drawn by the homeowner
    outline: list[LatLng] | None = None  # the shape the homeowner drew
    drawn_id: str | None = None  # e.g. "drawn/1"; Google's ID for clicked roofs

    @model_validator(mode="after")
    def _needs_an_id(self) -> "SelectedRoof":
        if self.building is None and self.drawn_id is None:
            raise ValueError("A roof needs a Google building or a drawn id.")
        return self

    @property
    def id(self) -> str:
        if self.building:
            return self.building.id
        if self.drawn_id is None:  # possible only via model_copy/model_construct
            raise ValueError("A roof needs a Google building or a drawn id.")
        return self.drawn_id
