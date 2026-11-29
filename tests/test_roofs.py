import math

import pytest

from roofsense.models import BuildingInsights, FaceSource, LatLng, RoofSegment
from roofsense.roofs import (
    DIRECTIONS,
    FLAT_ROOF_MAX_PITCH_DEGREES,
    FaceValidationError,
    add_face,
    add_roof,
    azimuth_for_direction,
    can_continue,
    compass_direction,
    continue_hint,
    delete_face,
    edit_face,
    face_action_label,
    face_label,
    included_faces,
    orientation_label,
    remove_roof,
    remove_roofs_at,
    roofs_to_submit,
    select_roof,
    suggested_roof,
    toggle_face,
    total_area_m2,
    update_faces,
)


def test_flat_face_without_a_direction_is_flat_not_unknown():
    """Drawn flat roofs have no azimuth; below the flat pitch it doesn't matter."""
    assert orientation_label(segment(pitch=0, azimuth=None)) == "flat"


def segment(pitch: float | None = 35, azimuth: float | None = 180, area: float = 50):
    return RoofSegment(pitch_degrees=pitch, azimuth_degrees=azimuth, area_m2=area)


def building(building_id: str, *segments: RoofSegment) -> BuildingInsights:
    return BuildingInsights(
        id=building_id,
        center=LatLng(latitude=52.1, longitude=13.2),
        bounding_box=None,
        imagery_quality="MEDIUM",
        imagery_date=None,
        whole_roof_area_m2=sum(s.area_m2 for s in segments),
        segments=list(segments),
    )


def house():
    """A gable roof: west and east faces."""
    return building(
        "buildings/house",
        segment(pitch=17.9, azimuth=251.1, area=21.8),
        segment(pitch=19.9, azimuth=75.0, area=20.1),
    )


def row(face: int | None, pitch=None, azimuth=None, area=None) -> dict:
    return {
        "face": face,
        "pitch_degrees": pitch,
        "azimuth_degrees": azimuth,
        "area_m2": area,
    }


def unchanged_rows(roof) -> list[dict]:
    return [
        row(i, f.pitch_degrees, f.azimuth_degrees, f.area_m2)
        for i, f in enumerate(roof.faces)
    ]


# --- Orientation ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("azimuth", "label"),
    [
        (0, "N"),
        (22.4, "N"),
        (22.5, "NE"),
        (90, "E"),
        (135, "SE"),
        (180, "S"),
        (225, "SW"),
        (270, "W"),
        (315, "NW"),
        (337.4, "NW"),
        (337.5, "N"),
        (360, "N"),
    ],
)
def test_azimuth_is_labelled_with_compass_direction(azimuth, label):
    assert orientation_label(segment(azimuth=azimuth)) == label


def test_flat_roof_threshold_is_ten_degrees():
    assert FLAT_ROOF_MAX_PITCH_DEGREES == 10


@pytest.mark.parametrize("pitch", [0, 1.9, 9.99])
def test_low_pitch_is_flat_regardless_of_azimuth(pitch):
    assert orientation_label(segment(pitch=pitch, azimuth=196)) == "flat"


def test_pitch_at_threshold_is_not_flat():
    assert orientation_label(segment(pitch=10, azimuth=180)) == "S"


@pytest.mark.parametrize(("pitch", "azimuth"), [(None, 180), (35, None), (None, None)])
def test_missing_data_is_unknown(pitch, azimuth):
    assert orientation_label(segment(pitch=pitch, azimuth=azimuth)) == "unknown"


@pytest.mark.parametrize(
    ("pitch", "azimuth", "label"),
    [
        (18.4, 270, "W 18°"),
        (35.6, 180, "S 36°"),
        (5, 270, "flat"),
        (None, 90, "unknown"),
    ],
)
def test_face_label_combines_direction_and_pitch(pitch, azimuth, label):
    assert face_label(segment(pitch=pitch, azimuth=azimuth)) == label


# Names for icon-only buttons: what they do and which face (read out by screen readers).


def test_face_action_label_names_action_roof_and_face():
    face = segment(pitch=35, azimuth=180)

    assert face_action_label("Edit", "roof 1", 2, face) == "Edit roof 1, face 2 (S 35°)"
    assert face_action_label("Include", "suggested roof", 1, face) == (
        "Include suggested roof, face 1 (S 35°)"
    )


@pytest.mark.parametrize(
    ("pitch", "azimuth", "described"), [(5, 270, "flat"), (None, None, "unknown")]
)
def test_face_action_label_for_faces_without_a_direction(pitch, azimuth, described):
    face = segment(pitch=pitch, azimuth=azimuth)

    assert (
        face_action_label("Delete", "roof 3", 1, face)
        == f"Delete roof 3, face 1 ({described})"
    )


# --- Selecting roofs ------------------------------------------------------------


def test_added_roof_starts_with_googles_faces():
    roofs = add_roof([], house())

    roof = roofs[0]
    assert roof.id == "buildings/house"
    assert [(f.pitch_degrees, f.azimuth_degrees, f.area_m2) for f in roof.faces] == [
        (17.9, 251.1, 21.8),
        (19.9, 75.0, 20.1),
    ]
    assert all(f.source == FaceSource.GOOGLE for f in roof.faces)


def test_same_building_is_not_added_twice():
    roofs = add_roof([], house())

    assert add_roof(roofs, house()) == roofs


def test_roofs_keep_their_order():
    garage = building("buildings/garage", segment(area=20))

    roofs = add_roof(add_roof([], house()), garage)

    assert [r.id for r in roofs] == ["buildings/house", "buildings/garage"]


def test_roof_is_removed_by_id():
    garage = building("buildings/garage", segment(area=20))
    roofs = add_roof(add_roof([], house()), garage)

    assert [r.id for r in remove_roof(roofs, "buildings/house")] == ["buildings/garage"]


def test_removing_unknown_roof_changes_nothing():
    roofs = add_roof([], house())

    assert remove_roof(roofs, "buildings/other") == roofs


# --- Editing faces --------------------------------------------------------------


def test_unchanged_rows_keep_google_source():
    roof = add_roof([], house())[0]

    updated = update_faces(roof, unchanged_rows(roof))

    assert all(f.source == FaceSource.GOOGLE for f in updated.faces)


def test_edited_value_marks_face_as_edited_and_keeps_original():
    roof = add_roof([], house())[0]
    rows = unchanged_rows(roof)
    rows[1]["pitch_degrees"] = 25

    updated = update_faces(roof, rows)

    face = updated.faces[1]
    assert face.pitch_degrees == 25
    assert face.source == FaceSource.EDITED
    assert (
        face.original.pitch_degrees == 19.9
    )  # Google's value kept for the account manager
    assert updated.faces[0].source == FaceSource.GOOGLE


def test_editing_back_to_original_value_is_google_again():
    roof = add_roof([], house())[0]
    rows = unchanged_rows(roof)
    rows[0]["area_m2"] = 30
    edited = update_faces(roof, rows)

    restored = update_faces(edited, unchanged_rows(roof))

    assert restored.faces[0].source == FaceSource.GOOGLE


def test_new_row_is_added_by_homeowner():
    roof = add_roof([], house())[0]
    rows = [*unchanged_rows(roof), row(None, pitch=30, azimuth=180, area=15)]

    updated = update_faces(roof, rows)

    assert len(updated.faces) == 3
    assert updated.faces[2].source == FaceSource.MANUAL
    assert updated.faces[2].original is None


def test_deleted_row_removes_face():
    roof = add_roof([], house())[0]

    updated = update_faces(roof, unchanged_rows(roof)[1:])

    assert len(updated.faces) == 1
    assert updated.faces[0].azimuth_degrees == 75.0
    assert updated.faces[0].source == FaceSource.GOOGLE


def test_completely_empty_new_row_is_ignored():
    roof = add_roof([], house())[0]

    updated = update_faces(roof, [*unchanged_rows(roof), row(None)])

    assert len(updated.faces) == 2


def test_nan_from_table_is_treated_as_empty():
    """The table widget delivers empty cells as NaN, not None."""
    roof = add_roof([], house())[0]
    nan = math.nan

    updated = update_faces(
        roof,
        [*unchanged_rows(roof), row(nan, pitch=30, azimuth=nan, area=15)],
    )

    assert updated.faces[2].azimuth_degrees is None
    assert updated.faces[2].source == FaceSource.MANUAL


def test_original_building_data_is_never_changed():
    roof = add_roof([], house())[0]
    rows = unchanged_rows(roof)
    rows[0]["pitch_degrees"] = 45

    updated = update_faces(roof, rows)

    assert updated.building.segments[0].pitch_degrees == 17.9


@pytest.mark.parametrize(
    ("column", "value", "message"),
    [
        ("pitch_degrees", 95, "Row 2: pitch must be between 0 and 90°"),
        ("pitch_degrees", -1, "Row 2: pitch must be between 0 and 90°"),
        ("azimuth_degrees", 400, "Row 2: azimuth must be between 0 and 360°"),
        ("area_m2", 0, "Row 2: area must be greater than 0 m²"),
        ("area_m2", None, "Row 2: please enter the area"),
    ],
)
def test_invalid_values_are_rejected_with_row_number(column, value, message):
    roof = add_roof([], house())[0]
    rows = unchanged_rows(roof)
    rows[1][column] = value

    with pytest.raises(FaceValidationError, match=message):
        update_faces(roof, rows)


# --- Totals and summaries use the homeowner's values ---------------------------


def test_total_area_uses_edited_values():
    garage = building("buildings/garage", segment(area=20))
    roofs = add_roof(add_roof([], house()), garage)
    rows = unchanged_rows(roofs[0])
    rows[0]["area_m2"] = 30

    roofs[0] = update_faces(roofs[0], rows)

    assert total_area_m2(roofs) == pytest.approx(30 + 20.1 + 20)


def test_total_area_of_no_roofs_is_zero():
    assert total_area_m2([]) == 0


def test_edit_face_changes_values_and_keeps_original():
    roof = add_roof([], house())[0]

    updated = edit_face(roof, 1, pitch=25, azimuth=75.0, area=20.1)

    assert updated.faces[1].pitch_degrees == 25
    assert updated.faces[1].source == FaceSource.EDITED
    assert updated.faces[1].original.pitch_degrees == 19.9
    assert updated.faces[0] == roof.faces[0]


def test_add_face_appends_manual_face():
    roof = add_roof([], house())[0]

    updated = add_face(roof, pitch=40, azimuth=180, area=30)

    assert len(updated.faces) == 3
    assert updated.faces[2].source == FaceSource.MANUAL


def test_delete_face_removes_only_that_face():
    roof = add_roof([], house())[0]

    updated = delete_face(roof, 0)

    assert [f.azimuth_degrees for f in updated.faces] == [75.0]
    assert updated.faces[0].source == FaceSource.GOOGLE


@pytest.mark.parametrize(
    ("pitch", "azimuth", "area", "message"),
    [
        (95, 180, 20, "^Pitch must be between 0 and 90°"),
        (30, 361, 20, "^Azimuth must be between 0 and 360°"),
        (30, 180, None, "^Please enter the area"),
        (30, 180, 0, "^Area must be greater than 0 m²"),
    ],
)
def test_single_face_errors_have_no_row_number(pitch, azimuth, area, message):
    roof = add_roof([], house())[0]

    with pytest.raises(FaceValidationError, match=message):
        edit_face(roof, 0, pitch=pitch, azimuth=azimuth, area=area)
    with pytest.raises(FaceValidationError, match=message):
        add_face(roof, pitch=pitch, azimuth=azimuth, area=area)


@pytest.mark.parametrize(
    ("azimuth", "direction"),
    [(0, "N"), (22.5, "NE"), (180, "S"), (260, "W"), (360, "N")],
)
def test_compass_direction_from_azimuth_alone(azimuth, direction):
    assert compass_direction(azimuth) == direction


def test_roofs_are_removed_by_position_for_replacing():
    garage = building("buildings/garage", segment(area=20))
    shed = building("buildings/shed", segment(area=10))
    roofs = add_roof(add_roof(add_roof([], house()), garage), shed)

    assert [r.id for r in remove_roofs_at(roofs, [0, 2])] == ["buildings/garage"]


# --- Ready for the next step ---------------------------------------------------------


def test_cannot_continue_without_roofs():
    assert not can_continue([])


def test_cannot_continue_when_all_faces_were_deleted():
    roof = add_roof([], house())[0]

    assert not can_continue([delete_face(delete_face(roof, 1), 0)])


def test_can_continue_with_one_roof_face():
    assert can_continue(add_roof([], house()))


# --- Why "Continue" is disabled (shown under the button) -----------------------------


def test_continue_hint_without_roofs_points_to_the_map():
    hint = continue_hint([], map_failed=False)

    assert hint.startswith("Add at least one roof to continue")
    assert "click your roof on the map" in hint
    assert "draw it yourself" in hint


def test_continue_hint_without_a_map_points_to_adding_by_hand():
    hint = continue_hint([], map_failed=True)

    assert hint.startswith("Add at least one roof to continue")
    assert "map" not in hint.removeprefix("Add at least one roof to continue")
    assert "Add a roof by hand" in hint


def test_continue_hint_for_roofs_without_faces():
    roof = delete_face(delete_face(add_roof([], house())[0], 1), 0)

    assert continue_hint([roof], map_failed=False).startswith(
        "Your roofs have no faces"
    )


def test_roofs_without_faces_are_not_submitted():
    house_roof = add_roof([], house())[0]
    empty = delete_face(delete_face(house_roof, 1), 0)

    assert roofs_to_submit([empty, house_roof]) == [house_roof]


# --- Picking a direction instead of typing degrees -----------------------------------


def test_directions_are_the_eight_compass_points_in_order():
    assert DIRECTIONS == ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]


def test_keeping_the_direction_keeps_the_exact_degrees():
    assert azimuth_for_direction("W", current=251) == 251


def test_a_new_direction_uses_its_centre():
    assert azimuth_for_direction("S", current=251) == 180
    assert azimuth_for_direction("NW", current=None) == 315


# --- Including or excluding Google's faces -------------------------------------------


def test_a_google_face_can_be_excluded_and_included_again():
    roof = select_roof(house())

    excluded = toggle_face(roof, 1)

    assert [f.excluded for f in excluded.faces] == [False, True]
    assert included_faces(excluded) == [excluded.faces[0]]
    assert toggle_face(excluded, 1).faces[1].excluded is False


def test_own_faces_are_deleted_not_excluded():
    own = add_face(select_roof(house()), pitch=30, azimuth=180, area=10)

    with pytest.raises(ValueError, match="delete"):
        toggle_face(own, 2)


def test_excluded_faces_do_not_count():
    roof = toggle_face(select_roof(house()), 1)

    assert total_area_m2([roof]) == pytest.approx(21.8)


def test_cannot_continue_when_every_face_is_excluded():
    roof = toggle_face(toggle_face(select_roof(house()), 0), 1)

    assert not can_continue([roof])


def test_excluded_faces_are_not_submitted():
    roof = toggle_face(select_roof(house()), 1)
    all_out = toggle_face(toggle_face(select_roof(house()), 0), 1)

    (submitted,) = roofs_to_submit([roof, all_out])

    assert [f.azimuth_degrees for f in submitted.faces] == [251.1]


def test_faces_switched_off_on_the_suggestion_are_left_out_when_adding():
    (roof,) = add_roof([], house(), excluded={0})

    assert [f.azimuth_degrees for f in roof.faces] == [75.0]  # only the east face
    assert not any(f.excluded for f in roof.faces)


def test_continue_hint_when_every_face_is_switched_off():
    roof = toggle_face(toggle_face(select_roof(house()), 0), 1)

    assert continue_hint([roof], map_failed=False) == (
        "All your roof faces are switched off. Switch one back on, or add a roof "
        "face, to continue."
    )


def test_the_suggestion_keeps_every_face_and_marks_the_switched_off_ones():
    roof = suggested_roof(house(), excluded={0})

    assert [f.azimuth_degrees for f in roof.faces] == [251.1, 75.0]  # rows stay put
    assert [f.excluded for f in roof.faces] == [True, False]
    assert total_area_m2([roof]) == pytest.approx(20.1)  # only what would be added
