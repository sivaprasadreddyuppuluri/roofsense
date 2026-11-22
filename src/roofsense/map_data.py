"""What the roof map shows, and the events it sends back - as plain data.

No Streamlit or Google code here: the map component in the browser draws
whatever these models describe, so this logic can be unit tested.
"""

from typing import Any

from pydantic import BaseModel, Field, ValidationError

from roofsense.models import BuildingInsights, LatLng, RoofFace, SelectedRoof
from roofsense.roofs import face_label, orientation_label, select_roof

CANDIDATE_COLOUR = "#f5b800"
# Distinct on satellite imagery; roof numbers on the map tell repeats apart.
ROOF_COLOURS = [
    "#0ea5e9",  # sky
    "#d946ef",  # fuchsia
    "#22c55e",  # green
    "#f97316",  # orange
    "#8b5cf6",  # violet
    "#14b8a6",  # teal
    "#ec4899",  # pink
    "#84cc16",  # lime
    "#3b82f6",  # blue
    "#e11d48",  # rose
]
MIN_OUTLINE_CORNERS = 3


class Point(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)

    @classmethod
    def of(cls, point: LatLng) -> "Point":
        return cls(lat=point.latitude, lng=point.longitude)

    def to_lat_lng(self) -> LatLng:
        return LatLng(latitude=self.lat, longitude=self.lng)


class FaceMarker(BaseModel):
    """An arrow pointing downhill (or a dot for flat/unknown faces) with a label."""

    lat: float
    lng: float
    rotation: float
    directional: bool
    label: str
    colour: str


class Outline(BaseModel):
    points: list[Point]
    colour: str


class MapLayers(BaseModel):
    markers: list[FaceMarker] = []
    outlines: list[Outline] = []
    click: Point | None = None

    def to_data(self) -> dict[str, Any]:
        return self.model_dump()


def roof_colour(index: int) -> str:
    return ROOF_COLOURS[index % len(ROOF_COLOURS)]


def map_layers(
    roofs: list[SelectedRoof],
    candidate: BuildingInsights | None,
    click: LatLng | None,
) -> MapLayers:
    """Everything the map draws: added roofs, the selected candidate, the click."""
    layers = MapLayers(click=Point.of(click) if click else None)
    for i, roof in enumerate(roofs):
        colour = roof_colour(i)
        if roof.outline:
            layers.outlines.append(
                Outline(points=[Point.of(p) for p in roof.outline], colour=colour)
            )
        layers.markers.extend(_markers(roof.faces, colour, number=i + 1))

    already_added = candidate is not None and any(r.id == candidate.id for r in roofs)
    if candidate is not None and not already_added:
        layers.markers.extend(_markers(select_roof(candidate).faces, CANDIDATE_COLOUR))
    return layers


def _markers(
    faces: list[RoofFace], colour: str, number: int | None = None
) -> list[FaceMarker]:
    """number: the roof's number in the homeowner's list; None for the candidate."""
    prefix = f"{number} · " if number is not None else ""
    markers = []
    for face in faces:
        if face.center is None:
            continue
        directional = orientation_label(face) not in ("flat", "unknown")
        markers.append(
            FaceMarker(
                lat=face.center.latitude,
                lng=face.center.longitude,
                rotation=(face.azimuth_degrees or 0) if directional else 0,
                directional=directional,
                label=prefix + face_label(face),
                colour=colour,
            )
        )
    return markers


# --- Events from the browser -----------------------------------------------------


def parse_click(value: Any) -> LatLng | None:
    """A map click sent by the browser, or None if there was none (or it's invalid)."""
    try:
        return Point.model_validate(value).to_lat_lng()
    except ValidationError:
        return None


def parse_outline(value: Any) -> list[LatLng] | None:
    """Corners of a roof outline drawn in the browser, or None."""
    if not isinstance(value, list) or len(value) < MIN_OUTLINE_CORNERS:
        return None
    try:
        return [Point.model_validate(p).to_lat_lng() for p in value]
    except ValidationError:
        return None
