"""Roofs the homeowner draws on the map, for buildings or wings Google doesn't cover.

A drawn outline gives us the footprint (plan area) - geometry, nothing estimated.
The homeowner adds what a footprint can't show: roof type, slope direction, pitch.
"""

import math
from collections.abc import Sequence
from enum import StrEnum

from pydantic import BaseModel

from roofsense.models import BuildingInsights, LatLng, RoofFace, SelectedRoof
from roofsense.onboarding import EARTH_RADIUS_M, distance_m
from roofsense.roofs import (
    FLAT_ROOF_MAX_PITCH_DEGREES,
    FaceValidationError,
    included_faces,
)

MIN_OUTLINE_AREA_M2 = 1
DRAWN_ID_PREFIX = "drawn/"
# Gable faces are marked this far from the outline's middle, towards their slope.
FACE_MARKER_OFFSET_M = 2
# Pre-fill for a drawn roof when no sloped roof data is available at all. A common
# pitch for German pitched roofs; agreed product default, the homeowner confirms it.
TYPICAL_PITCH_DEGREES = 35
# Only roofs this close to a drawn outline lend it their pitch (a wing, a garage).
MAX_PITCH_SOURCE_DISTANCE_M = 30
# Steeper "faces" are walls or dormer fronts in Google's data, not roof (finding 8).
MAX_ROOF_PITCH_DEGREES = 60
HIP_CORNERS = 4


class PitchSource(StrEnum):
    NEARBY_ROOF = "a roof you added nearby"
    SELECTED_ROOF = "the roof selected on the map"
    TYPICAL = "a common roof pitch"


class PitchPrefill(BaseModel):
    degrees: float
    source: PitchSource
    roof_index: int | None = None  # which added roof, for NEARBY_ROOF


class RoofType(StrEnum):
    FLAT = "Flat"
    SINGLE = "One slope"
    GABLE = "Gable (2 slopes)"
    HIP = "Hip (4 slopes)"


# --- Geometry --------------------------------------------------------------------


def outline_area_m2(points: list[LatLng]) -> float:
    """Footprint area of a drawn outline, in m² (shoelace formula)."""
    xy = _to_metres(_open_ring(points))
    if len(xy) < 3:
        return 0
    twice_area = sum(
        x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(xy, xy[1:] + xy[:1])
    )
    return abs(twice_area) / 2


def slope_options(points: list[LatLng]) -> list[tuple[float, float]]:
    """The two ways a gable can sit on the outline, as pairs of face azimuths.

    First: ridge along the longest edge (the usual case). Second: across it.
    Faces slope at right angles to the ridge.
    """
    ring = _to_metres(_open_ring(points))
    edges = list(zip(ring, ring[1:] + ring[:1]))
    (x1, y1), (x2, y2) = max(edges, key=lambda e: math.dist(*e))
    ridge = math.degrees(math.atan2(x2 - x1, y2 - y1)) % 180  # bearing, 0-180
    along = _pair(ridge + 90)
    across = _pair(ridge)
    return [along, across]


def _pair(azimuth: float) -> tuple[float, float]:
    first = round(azimuth % 180, 1)
    return (first, round(first + 180, 1))


def _open_ring(points: list[LatLng]) -> list[LatLng]:
    """Map shapes repeat the first corner at the end; drop it."""
    if len(points) > 1 and points[0] == points[-1]:
        return points[:-1]
    return points


def _to_metres(points: list[LatLng]) -> list[tuple[float, float]]:
    """(east, north) in metres from the first corner. Accurate for house-sized shapes.

    East-west degrees shrink towards the poles; scaling at the mean latitude makes
    the result independent of which corner was drawn first.
    """
    if not points:
        return []
    lat0, lng0 = points[0].latitude, points[0].longitude
    mean_lat = sum(p.latitude for p in points) / len(points)
    metres_per_degree = math.radians(1) * EARTH_RADIUS_M
    east_scale = metres_per_degree * math.cos(math.radians(mean_lat))
    return [
        ((p.longitude - lng0) * east_scale, (p.latitude - lat0) * metres_per_degree)
        for p in points
    ]


def _middle(points: list[LatLng]) -> LatLng:
    ring = _open_ring(points)
    return LatLng(
        latitude=sum(p.latitude for p in ring) / len(ring),
        longitude=sum(p.longitude for p in ring) / len(ring),
    )


def _moved(point: LatLng, metres: float, azimuth: float) -> LatLng:
    north = metres * math.cos(math.radians(azimuth))
    east = metres * math.sin(math.radians(azimuth))
    metres_per_degree = math.radians(1) * EARTH_RADIUS_M
    return LatLng(
        latitude=point.latitude + north / metres_per_degree,
        longitude=point.longitude
        + east / (metres_per_degree * math.cos(math.radians(point.latitude))),
    )


# --- Faces -----------------------------------------------------------------------


def drawn_faces(
    points: list[LatLng],
    roof_type: RoofType,
    pitch: float | None,
    azimuths: tuple[float, ...],
) -> list[RoofFace]:
    """Roof faces for a drawn outline. Area along the slope = footprint / cos(pitch)."""
    plan_area = outline_area_m2(points)
    if plan_area < MIN_OUTLINE_AREA_M2:
        raise FaceValidationError(
            "The drawn shape is too small. Please draw the roof outline again."
        )
    if pitch is None:
        raise FaceValidationError("Please enter the pitch.")
    if not 0 <= pitch < 90:
        raise FaceValidationError("Pitch must be below 90°.")
    if roof_type == RoofType.FLAT and pitch >= FLAT_ROOF_MAX_PITCH_DEGREES:
        raise FaceValidationError(
            f"A flat roof has a pitch below {FLAT_ROOF_MAX_PITCH_DEGREES}°."
        )

    if roof_type == RoofType.HIP:
        return _hip_faces(points, plan_area, pitch)

    middle = _middle(points)
    if roof_type == RoofType.FLAT:
        directions: tuple[float | None, ...] = (None,)
    elif roof_type == RoofType.SINGLE:
        directions = azimuths[:1]
    else:
        directions = azimuths[:2]

    face_area = plan_area / len(directions) / math.cos(math.radians(pitch))
    return [
        RoofFace(
            pitch_degrees=pitch,
            azimuth_degrees=azimuth,
            area_m2=face_area,
            drawn=True,
            position=(
                _moved(middle, FACE_MARKER_OFFSET_M, azimuth)
                if len(directions) > 1 and azimuth is not None
                else middle
            ),
        )
        for azimuth in directions
    ]


def _hip_faces(points: list[LatLng], plan_area: float, pitch: float) -> list[RoofFace]:
    """Four faces of a hip roof on a (roughly) rectangular outline, same pitch all round.

    Seen from above, a hip roof on an L x W rectangle (L >= W) has two trapezoid
    sides of (2L - W) * W / 4 each and two triangle ends of W² / 4 each. The split
    is scaled to the drawn footprint, because hand-drawn shapes aren't perfect.
    """
    ring = _open_ring(points)
    if len(ring) != HIP_CORNERS:
        raise FaceValidationError(
            "A hip roof needs an outline with 4 corners. For other shapes, draw "
            "each roof face separately and choose One slope."
        )
    xy = _to_metres(ring)
    edges = [math.dist(xy[i], xy[(i + 1) % 4]) for i in range(4)]
    pair_a, pair_b = (edges[0] + edges[2]) / 2, (edges[1] + edges[3]) / 2
    long, short = max(pair_a, pair_b), min(pair_a, pair_b)
    scale = plan_area / (long * short)
    slope = math.cos(math.radians(pitch))
    side_area = (2 * long - short) * short / 4 * scale / slope
    end_area = short**2 / 4 * scale / slope

    (side_1, side_2), (end_1, end_2) = slope_options(points)
    middle = _middle(points)

    def face(azimuth: float, area: float, marker_offset_m: float) -> RoofFace:
        return RoofFace(
            pitch_degrees=pitch,
            azimuth_degrees=azimuth,
            area_m2=area,
            drawn=True,
            position=_moved(middle, marker_offset_m, azimuth),
        )

    # Markers at each face's middle: a quarter of the width in from the long side,
    # the centroid of the end triangle (a third of its height in from the end).
    return [
        face(side_1, side_area, short / 4),
        face(side_2, side_area, short / 4),
        face(end_1, end_area, long / 2 - short / 6),
        face(end_2, end_area, long / 2 - short / 6),
    ]


def add_drawn_roof(
    roofs: list[SelectedRoof], outline: list[LatLng], faces: list[RoofFace]
) -> list[SelectedRoof]:
    roof = SelectedRoof(
        faces=faces, outline=_open_ring(outline), drawn_id=_next_drawn_id(roofs)
    )
    return [*roofs, roof]


def add_roof_by_hand(roofs: list[SelectedRoof]) -> list[SelectedRoof]:
    """An empty roof for when the map can't be used: no outline, faces added by hand."""
    return [*roofs, SelectedRoof(faces=[], drawn_id=_next_drawn_id(roofs))]


def _next_drawn_id(roofs: list[SelectedRoof]) -> str:
    used = [
        int(r.id.removeprefix(DRAWN_ID_PREFIX))
        for r in roofs
        if r.id.startswith(DRAWN_ID_PREFIX)
    ]
    return f"{DRAWN_ID_PREFIX}{max(used, default=0) + 1}"


def pitch_prefill(
    outline: list[LatLng],
    roofs: list[SelectedRoof],
    candidate: BuildingInsights | None,
) -> PitchPrefill:
    """Pitch to pre-fill for a drawn roof: the nearest roof's, else a common default.

    A missing wing usually has the pitch of the house it belongs to - not of a
    garage across the garden. Nearest = closest face to the outline's middle,
    within MAX_PITCH_SOURCE_DISTANCE_M. Its faces are averaged weighted by area.
    """
    middle = _middle(outline)
    sources: list[tuple[float, float, PitchSource, int | None]] = []
    for i, roof in enumerate(roofs):
        faces = [(f.pitch_degrees, f.area_m2, f.center) for f in included_faces(roof)]
        if found := _distance_and_pitch(middle, faces):
            sources.append((*found, PitchSource.NEARBY_ROOF, i))
    if candidate is not None and not any(r.id == candidate.id for r in roofs):
        faces = [
            (s.pitch_degrees, s.area_m2, s.center or candidate.center)
            for s in candidate.segments
        ]
        if found := _distance_and_pitch(middle, faces):
            sources.append((*found, PitchSource.SELECTED_ROOF, None))

    if not sources:
        return PitchPrefill(degrees=TYPICAL_PITCH_DEGREES, source=PitchSource.TYPICAL)
    _, degrees, source, index = min(sources, key=lambda s: s[0])
    return PitchPrefill(degrees=degrees, source=source, roof_index=index)


def _distance_and_pitch(
    middle: LatLng, faces: Sequence[tuple[float | None, float, LatLng | None]]
) -> tuple[float, float] | None:
    """(distance to the nearest face, area-weighted pitch), or None if not usable."""
    sloped = [
        (pitch, area, position)
        for pitch, area, position in faces
        if pitch is not None
        and FLAT_ROOF_MAX_PITCH_DEGREES <= pitch <= MAX_ROOF_PITCH_DEGREES
        and area > 0
    ]
    positions = [p for _, _, p in sloped if p is not None]
    if not positions:
        return None
    distance = min(
        distance_m(middle.latitude, middle.longitude, p.latitude, p.longitude)
        for p in positions
    )
    if distance > MAX_PITCH_SOURCE_DISTANCE_M:
        return None
    total_area = sum(area for _, area, _ in sloped)
    pitch = sum(pitch * area for pitch, area, _ in sloped) / total_area
    return distance, round(pitch)


# --- Overlap: never count a roof twice ---------------------------------------------
# Google gives no roof outlines, only face centres. A Google roof overlaps a drawn
# outline when one of its face centres lies inside it. Two drawn outlines overlap
# when a corner (or the middle) of one lies inside the other.


def point_in_outline(point: LatLng, outline: list[LatLng]) -> bool:
    """Is the point inside the outline? (Ray casting: count edge crossings.)"""
    ring = _open_ring(outline)
    if len(ring) < 3:
        return False
    *corners, (px, py) = _to_metres([*ring, point])
    inside = False
    for (x1, y1), (x2, y2) in zip(corners, corners[1:] + corners[:1]):
        if (y1 > py) != (y2 > py) and px < x1 + (py - y1) * (x2 - x1) / (y2 - y1):
            inside = not inside
    return inside


def roofs_under_outline(roofs: list[SelectedRoof], outline: list[LatLng]) -> list[int]:
    """Positions of added roofs that a newly drawn outline would overlap."""
    hits = []
    for i, roof in enumerate(roofs):
        if roof.outline:
            overlaps = _outlines_overlap(roof.outline, outline)
        else:
            overlaps = any(point_in_outline(p, outline) for p in _face_points(roof))
        if overlaps:
            hits.append(i)
    return hits


def drawn_roofs_covering(
    roofs: list[SelectedRoof], building: BuildingInsights
) -> list[int]:
    """Positions of drawn roofs that already cover a Google building."""
    points = [s.center for s in building.segments if s.center] or [building.center]
    return [
        i
        for i, roof in enumerate(roofs)
        if roof.outline and any(point_in_outline(p, roof.outline) for p in points)
    ]


def _face_points(roof: SelectedRoof) -> list[LatLng]:
    if roof.building:
        points = [s.center for s in roof.building.segments if s.center]
        return points or [roof.building.center]
    return [f.center for f in roof.faces if f.center]


def _outlines_overlap(a: list[LatLng], b: list[LatLng]) -> bool:
    return any(point_in_outline(p, b) for p in [*a, _middle(a)]) or any(
        point_in_outline(p, a) for p in [*b, _middle(b)]
    )
