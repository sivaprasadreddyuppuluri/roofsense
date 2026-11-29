"""What the roof map shows, and the events it sends back - as plain data.

No Streamlit or Google code here: the map component in the browser draws
whatever these models describe, so this logic can be unit tested.
"""

from typing import Any

from pydantic import BaseModel, Field, ValidationError

from roofsense.models import (
    BuildingInsights,
    LatLng,
    RoofFace,
    SelectedRoof,
)
from roofsense.roofs import (
    face_label,
    orientation_label,
    suggested_roof,
)

CANDIDATE = "candidate"  # face clicks on the suggested roof, not an added one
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


class FaceLabel(BaseModel):
    """One roof face on the map: a label at its centre, with a small downhill
    arrow if it has a direction. Google gives no face outlines, so no shapes."""

    lat: float  # the face's centre
    lng: float
    rotation: float  # downhill direction for the arrow, 0 = north
    directional: bool
    label: str
    colour: str
    excluded: bool  # switched off by the homeowner: drawn dashed, not counted
    clickable: bool  # Google's faces can be switched on/off by clicking them
    roof: str  # CANDIDATE or the roof's id, sent back when the face is clicked
    index: int  # position in that roof's faces


class Outline(BaseModel):
    points: list[Point]
    colour: str


class MapLayers(BaseModel):
    faces: list[FaceLabel] = []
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
    candidate_excluded: set[int] | frozenset[int] = frozenset(),
) -> MapLayers:
    """Everything the map draws: added roofs, the suggested roof, the click."""
    layers = MapLayers(click=Point.of(click) if click else None)
    for i, roof in enumerate(roofs):
        colour = roof_colour(i)
        if roof.outline:
            layers.outlines.append(
                Outline(points=[Point.of(p) for p in roof.outline], colour=colour)
            )
        layers.faces.extend(_labels(roof.faces, colour, roof.id, number=i + 1))

    already_added = candidate is not None and any(r.id == candidate.id for r in roofs)
    if candidate is not None and not already_added:
        # In the colour it will get once added, so map and list match.
        faces = suggested_roof(candidate, candidate_excluded).faces
        layers.faces.extend(_labels(faces, roof_colour(len(roofs)), CANDIDATE))
    return layers


def _labels(
    faces: list[RoofFace], colour: str, roof: str, number: int | None = None
) -> list[FaceLabel]:
    """number: the roof's number in the homeowner's list; None for the candidate."""
    prefix = f"{number} · " if number is not None else ""
    labels = []
    for index, face in enumerate(faces):
        if face.center is None:
            continue  # nowhere to draw it
        directional = orientation_label(face) not in ("flat", "unknown")
        labels.append(
            FaceLabel(
                lat=face.center.latitude,
                lng=face.center.longitude,
                rotation=(face.azimuth_degrees or 0) if directional else 0,
                directional=directional,
                label=prefix + face_label(face),
                colour=colour,
                excluded=face.excluded,
                clickable=face.original is not None,
                roof=roof,
                index=index,
            )
        )
    return labels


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


def parse_face_click(value: Any) -> tuple[str, int] | None:
    """A click on a face (which roof, which face), or None if there was none."""
    if not isinstance(value, dict):
        return None
    roof, index = value.get("roof"), value.get("index")
    if (
        isinstance(roof, str)
        and isinstance(index, int)
        and not isinstance(index, bool)
        and index >= 0
    ):
        return roof, index
    return None
