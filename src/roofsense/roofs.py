"""Business rules for roofs: orientation labels, the homeowner's roof selection and edits."""

import math
from typing import Any, Protocol

from roofsense.models import BuildingInsights, RoofFace, SelectedRoof

# Below this pitch a roof counts as flat: orientation is not meaningful and panels
# are typically mounted on tilted frames. Agreed product default, not a Google value.
FLAT_ROOF_MAX_PITCH_DEGREES = 10

_COMPASS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]


class Face(Protocol):
    """Anything with a pitch and a direction: Google's segments, homeowner and saved faces."""

    pitch_degrees: float | None
    azimuth_degrees: float | None


class FaceValidationError(ValueError):
    """A homeowner's edit is not a plausible roof face. Message is shown to the user."""


# --- Labels ----------------------------------------------------------------------


def orientation_label(face: Face) -> str:
    """8-point compass direction a roof face points to, "flat" or "unknown"."""
    if (
        face.pitch_degrees is not None
        and face.pitch_degrees < FLAT_ROOF_MAX_PITCH_DEGREES
    ):
        return "flat"  # direction doesn't matter (and drawn flat roofs have none)
    if face.pitch_degrees is None or face.azimuth_degrees is None:
        return "unknown"
    return compass_direction(face.azimuth_degrees)


DIRECTIONS = list(_COMPASS)  # what a homeowner picks, instead of typing degrees


def azimuth_for_direction(direction: str, *, current: float | None) -> float:
    """Degrees for a picked direction: the exact current value if it's still that
    direction (e.g. Google's 251° stays 251° for W), else the direction's centre."""
    if current is not None and compass_direction(current) == direction:
        return current
    return _COMPASS.index(direction) * 45.0


def compass_direction(azimuth: float) -> str:
    """8-point compass direction, e.g. 260 -> "W"."""
    # Each direction covers 45°, centred on it: N is 337.5° up to (not incl.) 22.5°.
    return _COMPASS[int((azimuth + 22.5) // 45) % 8]


def face_label(face: Face) -> str:
    """Short label for one roof face, e.g. "W 18°", "flat" or "unknown"."""
    direction = orientation_label(face)
    if direction in ("flat", "unknown"):
        return direction
    return f"{direction} {face.pitch_degrees:.0f}°"


def face_action_label(action: str, roof_name: str, face_no: int, face: Face) -> str:
    """Accessible name for a face's button or switch, e.g. "Edit roof 1, face 2 (S 35°)"
    or "Include suggested roof, face 1 (S 35°)".

    Says what it does and to which face, so a screen reader doesn't announce the
    same "edit" on every row. face_no is 1-based, as shown.
    """
    return f"{action} {roof_name}, face {face_no} ({face_label(face)})"


def continue_hint(roofs: list[SelectedRoof], *, map_failed: bool) -> str:
    """Why "Continue" is disabled and what to do, shown as text under the button."""
    if any(f.excluded for roof in roofs for f in roof.faces):
        return (
            "All your roof faces are switched off. Switch one back on, or add a "
            "roof face, to continue."
        )
    if roofs:
        return (
            "Your roofs have no faces. Add a roof face, or another roof, to continue."
        )
    if map_failed:
        return (
            "Add at least one roof to continue: use “Add a roof by hand” above, "
            "then add its faces."
        )
    return "Add at least one roof to continue: click your roof on the map, or draw it yourself."


# --- Selection -------------------------------------------------------------------


def select_roof(building: BuildingInsights) -> SelectedRoof:
    """A roof as Google sees it, before any homeowner edits."""
    faces = [
        RoofFace(
            pitch_degrees=s.pitch_degrees,
            azimuth_degrees=s.azimuth_degrees,
            area_m2=s.area_m2,
            original=s,
        )
        for s in building.segments
        if s.area_m2 > 0
    ]
    return SelectedRoof(building=building, faces=faces)


def add_roof(
    roofs: list[SelectedRoof],
    building: BuildingInsights,
    excluded: set[int] | frozenset[int] = frozenset(),
) -> list[SelectedRoof]:
    """Add a roof unless that building is already selected (avoids double-counting area).

    excluded: faces the homeowner switched off on the suggested roof; they're left
    out of the added roof altogether.
    """
    if any(r.id == building.id for r in roofs):
        return roofs
    roof = select_roof(building)
    faces = [f for i, f in enumerate(roof.faces) if i not in excluded]
    return [*roofs, roof.model_copy(update={"faces": faces})]


def suggested_roof(
    building: BuildingInsights, excluded: set[int] | frozenset[int] = frozenset()
) -> SelectedRoof:
    """The suggested roof as shown before adding: every face, in Google's order,
    with the ones switched off marked (add_roof then leaves those out)."""
    roof = select_roof(building)
    faces = [
        f.model_copy(update={"excluded": i in excluded})
        for i, f in enumerate(roof.faces)
    ]
    return roof.model_copy(update={"faces": faces})


def included_faces(roof: SelectedRoof) -> list[RoofFace]:
    """The faces that count: all but the Google faces the homeowner excluded."""
    return [f for f in roof.faces if not f.excluded]


def toggle_face(roof: SelectedRoof, index: int) -> SelectedRoof:
    """Exclude one of Google's faces, or include it again. Own faces are deleted."""
    face = roof.faces[index]
    if face.original is None:
        raise ValueError("Faces the homeowner added are deleted, not excluded.")
    faces = list(roof.faces)
    faces[index] = face.model_copy(update={"excluded": not face.excluded})
    return roof.model_copy(update={"faces": faces})


def remove_roof(roofs: list[SelectedRoof], building_id: str) -> list[SelectedRoof]:
    return [r for r in roofs if r.id != building_id]


def remove_roofs_at(
    roofs: list[SelectedRoof], indices: list[int]
) -> list[SelectedRoof]:
    """Remove roofs by list position, e.g. the ones a new roof replaces."""
    return [r for i, r in enumerate(roofs) if i not in indices]


def roofs_to_submit(roofs: list[SelectedRoof]) -> list[SelectedRoof]:
    """The roofs to save, with their included faces only (excluded ones aren't
    sent); roofs left without faces are dropped (nothing to quote on)."""
    submitted = []
    for roof in roofs:
        if faces := included_faces(roof):
            submitted.append(roof.model_copy(update={"faces": faces}))
    return submitted


def can_continue(roofs: list[SelectedRoof]) -> bool:
    """At least one included roof face to quote on before the homeowner moves on."""
    return any(included_faces(roof) for roof in roofs)


def total_area_m2(roofs: list[SelectedRoof]) -> float:
    return sum(f.area_m2 for r in roofs for f in included_faces(r))


# --- Editing ---------------------------------------------------------------------


def update_faces(roof: SelectedRoof, rows: list[dict[str, Any]]) -> SelectedRoof:
    """Apply the homeowner's table to a roof.

    Each row has "face" (index into roof.faces, or None for a new row) plus
    "pitch_degrees", "azimuth_degrees" and "area_m2". Rows missing from the
    table are deleted faces. Raises FaceValidationError for implausible values.
    """
    faces = []
    for number, row in enumerate(rows, start=1):
        pitch = _value(row.get("pitch_degrees"))
        azimuth = _value(row.get("azimuth_degrees"))
        area = _value(row.get("area_m2"))
        index = _value(row.get("face"))

        if index is None and pitch is None and azimuth is None and area is None:
            continue  # empty row the homeowner added but didn't fill in

        if problem := _problem(pitch, azimuth, area):
            raise FaceValidationError(f"Row {number}: {problem}")
        values = {"pitch_degrees": pitch, "azimuth_degrees": azimuth, "area_m2": area}
        if index is None:
            faces.append(RoofFace(**values))
        else:  # keep what we know about the face: Google's values, drawn, position
            faces.append(roof.faces[int(index)].model_copy(update=values))
    return roof.model_copy(update={"faces": faces})


def _value(value: Any) -> Any:
    """Table cells arrive as None or NaN when empty."""
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    return value


def _problem(
    pitch: float | None, azimuth: float | None, area: float | None
) -> str | None:
    """Why a face's values are implausible, or None if they're fine."""
    if pitch is not None and not 0 <= pitch <= 90:
        return "pitch must be between 0 and 90°."
    if azimuth is not None and not 0 <= azimuth <= 360:
        return "azimuth must be between 0 and 360°."
    if area is None:
        return "please enter the area."
    if area <= 0:
        return "area must be greater than 0 m²."
    return None


# --- Single-face operations (edit dialog) ---------------------------------------


def edit_face(
    roof: SelectedRoof,
    index: int,
    pitch: float | None,
    azimuth: float | None,
    area: float | None,
) -> SelectedRoof:
    rows = _rows(roof)
    rows[index].update(pitch_degrees=pitch, azimuth_degrees=azimuth, area_m2=area)
    return _apply_single(roof, rows, pitch, azimuth, area)


def add_face(
    roof: SelectedRoof, pitch: float | None, azimuth: float | None, area: float | None
) -> SelectedRoof:
    new_row = {
        "face": None,
        "pitch_degrees": pitch,
        "azimuth_degrees": azimuth,
        "area_m2": area,
    }
    return _apply_single(roof, [*_rows(roof), new_row], pitch, azimuth, area)


def delete_face(roof: SelectedRoof, index: int) -> SelectedRoof:
    return update_faces(roof, [r for r in _rows(roof) if r["face"] != index])


def _rows(roof: SelectedRoof) -> list[dict[str, Any]]:
    return [
        {
            "face": i,
            "pitch_degrees": f.pitch_degrees,
            "azimuth_degrees": f.azimuth_degrees,
            "area_m2": f.area_m2,
        }
        for i, f in enumerate(roof.faces)
    ]


def _apply_single(
    roof: SelectedRoof,
    rows: list[dict[str, Any]],
    pitch: float | None,
    azimuth: float | None,
    area: float | None,
) -> SelectedRoof:
    # Validate first so a dialog gets a message without a row number.
    if problem := _problem(pitch, azimuth, area):
        raise FaceValidationError(problem[0].upper() + problem[1:])
    return update_faces(roof, rows)
