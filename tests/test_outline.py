import math

import pytest

from roofsense.models import (
    BuildingInsights,
    FaceSource,
    LatLng,
    RoofSegment,
)
from roofsense.onboarding import distance_m
from roofsense.outline import (
    MAX_PITCH_SOURCE_DISTANCE_M,
    TYPICAL_PITCH_DEGREES,
    PitchSource,
    RoofType,
    add_drawn_roof,
    add_roof_by_hand,
    drawn_faces,
    drawn_roofs_covering,
    outline_area_m2,
    pitch_prefill,
    point_in_outline,
    roofs_under_outline,
    slope_options,
)
from roofsense.roofs import FaceValidationError, add_roof, edit_face, toggle_face

# A fictional, north-aligned rectangle: 0.0001° of latitude (~11.1 m) tall and
# 0.0002° of longitude (~13.7 m at 52°N) wide - so its long side runs east-west.
SW = LatLng(latitude=52.1, longitude=13.2)
SE = LatLng(latitude=52.1, longitude=13.2002)
NE = LatLng(latitude=52.1001, longitude=13.2002)
NW = LatLng(latitude=52.1001, longitude=13.2)
RECTANGLE = [SW, SE, NE, NW]


def expected_rectangle_area() -> float:
    width = distance_m(52.1, 13.2, 52.1, 13.2002)
    height = distance_m(52.1, 13.2, 52.1001, 13.2)
    return width * height


# --- Footprint area ---------------------------------------------------------------


def test_area_of_rectangle_matches_side_lengths():
    assert outline_area_m2(RECTANGLE) == pytest.approx(
        expected_rectangle_area(), rel=0.001
    )


def test_area_does_not_depend_on_drawing_direction():
    assert outline_area_m2(RECTANGLE[::-1]) == pytest.approx(outline_area_m2(RECTANGLE))


def test_closing_point_repeated_by_the_map_is_ignored():
    assert outline_area_m2([*RECTANGLE, SW]) == pytest.approx(
        outline_area_m2(RECTANGLE)
    )


def test_l_shape_is_measured_without_the_missing_corner():
    # Rectangle minus its north-east quarter.
    mid_lat, mid_lng = 52.10005, 13.2001
    l_shape = [
        SW,
        SE,
        LatLng(latitude=mid_lat, longitude=13.2002),
        LatLng(latitude=mid_lat, longitude=mid_lng),
        LatLng(latitude=52.1001, longitude=mid_lng),
        NW,
    ]

    assert outline_area_m2(l_shape) == pytest.approx(
        expected_rectangle_area() * 3 / 4, rel=0.001
    )


@pytest.mark.parametrize("points", [[], [SW], [SW, NE]])
def test_fewer_than_three_corners_have_no_area(points):
    assert outline_area_m2(points) == 0


# --- Slope directions ------------------------------------------------------------


def test_first_option_has_ridge_along_the_long_side():
    """Long side runs east-west, so a gable along it slopes north and south."""
    options = slope_options(RECTANGLE)

    assert options[0] == pytest.approx((0, 180), abs=0.5)
    assert options[1] == pytest.approx((90, 270), abs=0.5)


def test_slope_options_follow_a_rotated_house():
    # The same kind of rectangle, turned so its long side points north-east.
    centre_lat, centre_lng = 52.1, 13.2
    lat_m = 1 / 111_195
    lng_m = 1 / (111_195 * math.cos(math.radians(centre_lat)))

    def corner(along: float, across: float) -> LatLng:
        # "along" runs towards bearing 45°, "across" towards bearing 135°.
        north = (along - across) * math.cos(math.radians(45))
        east = (along + across) * math.sin(math.radians(45))
        return LatLng(
            latitude=centre_lat + north * lat_m, longitude=centre_lng + east * lng_m
        )

    rotated = [corner(0, 0), corner(14, 0), corner(14, 9), corner(0, 9)]

    options = slope_options(rotated)

    # Ridge along the long (north-east) side: faces slope north-west and south-east.
    assert options[0] == pytest.approx((135, 315), abs=0.5)


# --- Faces from a drawn outline --------------------------------------------------


def test_gable_splits_footprint_into_two_sloped_faces():
    faces = drawn_faces(RECTANGLE, RoofType.GABLE, pitch=30, azimuths=(0, 180))

    plan = outline_area_m2(RECTANGLE)
    sloped_half = plan / 2 / math.cos(math.radians(30))
    assert [f.azimuth_degrees for f in faces] == [0, 180]
    assert all(f.pitch_degrees == 30 for f in faces)
    assert [f.area_m2 for f in faces] == pytest.approx([sloped_half, sloped_half])
    assert all(f.source == FaceSource.DRAWN for f in faces)


def test_single_slope_is_one_face_with_the_whole_area():
    faces = drawn_faces(RECTANGLE, RoofType.SINGLE, pitch=20, azimuths=(180,))

    assert len(faces) == 1
    assert faces[0].azimuth_degrees == 180
    assert faces[0].area_m2 == pytest.approx(
        outline_area_m2(RECTANGLE) / math.cos(math.radians(20))
    )


def test_flat_roof_has_no_direction_and_the_footprint_area():
    faces = drawn_faces(RECTANGLE, RoofType.FLAT, pitch=0, azimuths=())

    assert len(faces) == 1
    assert faces[0].azimuth_degrees is None
    assert faces[0].area_m2 == pytest.approx(outline_area_m2(RECTANGLE))


def test_drawn_faces_have_a_map_position_inside_the_outline():
    faces = drawn_faces(RECTANGLE, RoofType.GABLE, pitch=30, azimuths=(0, 180))

    north, south = faces[0].center, faces[1].center
    assert SW.latitude < south.latitude < north.latitude < NW.latitude
    assert SW.longitude < north.longitude < SE.longitude


@pytest.mark.parametrize(
    ("pitch", "message"),
    [
        (None, "Please enter the pitch"),
        (90, "Pitch must be below 90°"),
        (-1, "Pitch must be below 90°"),
    ],
)
def test_implausible_pitch_is_rejected(pitch, message):
    with pytest.raises(FaceValidationError, match=message):
        drawn_faces(RECTANGLE, RoofType.GABLE, pitch=pitch, azimuths=(0, 180))


def test_flat_roof_must_have_a_low_pitch():
    with pytest.raises(FaceValidationError, match="A flat roof has a pitch below 10°"):
        drawn_faces(RECTANGLE, RoofType.FLAT, pitch=25, azimuths=())


def test_tiny_outline_is_rejected():
    tiny = [SW, LatLng(latitude=52.1, longitude=13.200001), NW]

    with pytest.raises(FaceValidationError, match="too small"):
        drawn_faces(tiny, RoofType.FLAT, pitch=0, azimuths=())


# --- Adding the drawn roof -------------------------------------------------------


def test_drawn_roof_is_added_with_its_outline():
    faces = drawn_faces(RECTANGLE, RoofType.GABLE, pitch=30, azimuths=(0, 180))

    roofs = add_drawn_roof([], RECTANGLE, faces)

    assert roofs[0].id == "drawn/1"
    assert roofs[0].building is None
    assert roofs[0].outline == RECTANGLE
    assert len(roofs[0].faces) == 2


def test_drawn_roofs_get_unique_ids_even_after_removal():
    faces = drawn_faces(RECTANGLE, RoofType.FLAT, pitch=0, azimuths=())
    roofs = add_drawn_roof(add_drawn_roof([], RECTANGLE, faces), RECTANGLE, faces)
    roofs = [r for r in roofs if r.id != "drawn/1"]

    roofs = add_drawn_roof(roofs, RECTANGLE, faces)

    assert [r.id for r in roofs] == ["drawn/2", "drawn/3"]


# --- Adding a roof by hand (when the map can't be used) --------------------------


def test_roof_by_hand_starts_empty_without_an_outline():
    roofs = add_roof_by_hand([])

    assert roofs[0].id == "drawn/1"
    assert roofs[0].building is None
    assert roofs[0].outline is None
    assert roofs[0].faces == []


def test_roof_by_hand_gets_the_next_free_id_after_drawn_roofs():
    faces = drawn_faces(RECTANGLE, RoofType.FLAT, pitch=0, azimuths=())

    roofs = add_roof_by_hand(add_drawn_roof([], RECTANGLE, faces))

    assert [r.id for r in roofs] == ["drawn/1", "drawn/2"]


def test_editing_a_drawn_face_keeps_it_drawn_and_on_the_map():
    faces = drawn_faces(RECTANGLE, RoofType.GABLE, pitch=30, azimuths=(0, 180))
    roof = add_drawn_roof([], RECTANGLE, faces)[0]

    updated = edit_face(roof, 0, pitch=35, azimuth=0, area=faces[0].area_m2)

    assert updated.faces[0].pitch_degrees == 35
    assert updated.faces[0].source == FaceSource.DRAWN
    assert updated.faces[0].center == faces[0].center


# --- Hip roofs ----------------------------------------------------------------------


def rectangle_sides() -> tuple[float, float]:
    """(long, short) side of RECTANGLE in metres: east-west is the long side."""
    return distance_m(52.1, 13.2, 52.1, 13.2002), distance_m(52.1, 13.2, 52.1001, 13.2)


def test_hip_roof_has_four_faces_sloping_away_from_each_side():
    faces = drawn_faces(RECTANGLE, RoofType.HIP, pitch=30, azimuths=())

    assert [f.azimuth_degrees for f in faces] == pytest.approx([0, 180, 90, 270])
    assert all(f.pitch_degrees == 30 for f in faces)
    assert all(f.source == FaceSource.DRAWN for f in faces)


def test_hip_roof_splits_the_footprint_by_geometry():
    """Long sides are trapezoids: (2L - W) * W / 4. Short ends are triangles: W² / 4."""
    long, short = rectangle_sides()
    slope = math.cos(math.radians(30))

    faces = drawn_faces(RECTANGLE, RoofType.HIP, pitch=30, azimuths=())

    side = (2 * long - short) * short / 4 / slope
    end = short**2 / 4 / slope
    assert [f.area_m2 for f in faces] == pytest.approx(
        [side, side, end, end], rel=0.002
    )


def test_hip_roof_total_is_footprint_over_cos_pitch():
    faces = drawn_faces(RECTANGLE, RoofType.HIP, pitch=40, azimuths=())

    assert sum(f.area_m2 for f in faces) == pytest.approx(
        outline_area_m2(RECTANGLE) / math.cos(math.radians(40))
    )


def test_square_hip_roof_is_four_equal_triangles():
    square = [
        LatLng(latitude=52.1, longitude=13.2),
        LatLng(latitude=52.1, longitude=13.2 + 0.0001 / math.cos(math.radians(52.1))),
        LatLng(
            latitude=52.1001,
            longitude=13.2 + 0.0001 / math.cos(math.radians(52.1)),
        ),
        LatLng(latitude=52.1001, longitude=13.2),
    ]

    faces = drawn_faces(square, RoofType.HIP, pitch=30, azimuths=())

    areas = [f.area_m2 for f in faces]
    assert areas == pytest.approx([areas[0]] * 4, rel=0.01)


def test_hip_roof_needs_four_corners():
    five_corners = [*RECTANGLE, LatLng(latitude=52.10005, longitude=13.19995)]

    with pytest.raises(FaceValidationError, match="4 corners"):
        drawn_faces(five_corners, RoofType.HIP, pitch=30, azimuths=())


def test_hip_faces_are_marked_inside_the_outline():
    faces = drawn_faces(RECTANGLE, RoofType.HIP, pitch=30, azimuths=())

    for face in faces:
        assert SW.latitude < face.center.latitude < NW.latitude
        assert SW.longitude < face.center.longitude < SE.longitude


# --- Pitch pre-fill: the nearest roof ----------------------------------------------

HERE = LatLng(latitude=52.10005, longitude=13.2001)  # middle of RECTANGLE


def roof_near(
    lat_offset_m: float, *faces: tuple[float, float], building_id: str = "b/1"
) -> BuildingInsights:
    """A building whose faces sit lat_offset_m north of RECTANGLE's middle.

    faces: (pitch, area) pairs.
    """
    centre = LatLng(
        latitude=HERE.latitude + lat_offset_m / 111_195, longitude=HERE.longitude
    )
    return BuildingInsights(
        id=building_id,
        center=centre,
        bounding_box=None,
        imagery_quality="MEDIUM",
        imagery_date=None,
        whole_roof_area_m2=None,
        segments=[
            RoofSegment(
                pitch_degrees=pitch, azimuth_degrees=180, area_m2=area, center=centre
            )
            for pitch, area in faces
        ],
    )


def test_prefill_uses_the_nearest_added_roof():
    house = roof_near(10, (19, 50), building_id="b/house")
    garage = roof_near(25, (40, 20), building_id="b/garage")
    roofs = add_roof(add_roof([], garage), house)

    prefill = pitch_prefill(RECTANGLE, roofs, candidate=None)

    assert prefill.degrees == 19
    assert prefill.source == PitchSource.NEARBY_ROOF
    assert prefill.roof_index == 1  # the house, second in the list


def test_prefill_uses_the_selected_roof_when_it_is_nearest():
    garage = roof_near(25, (40, 20), building_id="b/garage")
    house = roof_near(5, (19, 50), building_id="b/house")

    prefill = pitch_prefill(RECTANGLE, add_roof([], garage), candidate=house)

    assert prefill.degrees == 19
    assert prefill.source == PitchSource.SELECTED_ROOF
    assert prefill.roof_index is None


def test_prefill_ignores_faces_the_homeowner_excluded():
    # A face switched off (e.g. the neighbour's) mustn't set the pitch.
    house = roof_near(10, (19, 50), (40, 50), building_id="b/house")
    roofs = [toggle_face(add_roof([], house)[0], 1)]

    prefill = pitch_prefill(RECTANGLE, roofs, candidate=None)

    assert prefill.degrees == 19


def test_prefill_weights_faces_by_area():
    house = roof_near(5, (40, 10), (20, 30))

    prefill = pitch_prefill(RECTANGLE, [], candidate=house)

    assert prefill.degrees == 25  # (40*10 + 20*30) / 40


@pytest.mark.parametrize("ignored", [5, 75])  # flat, or a wall rather than a roof
def test_prefill_ignores_flat_and_near_vertical_faces(ignored):
    house = roof_near(5, (ignored, 100), (20, 30))

    assert pitch_prefill(RECTANGLE, [], candidate=house).degrees == 20


def test_roofs_far_away_are_not_used():
    far = roof_near(MAX_PITCH_SOURCE_DISTANCE_M + 5, (19, 50))

    prefill = pitch_prefill(RECTANGLE, add_roof([], far), candidate=None)

    assert prefill.degrees == TYPICAL_PITCH_DEGREES == 35
    assert prefill.source == PitchSource.TYPICAL


def test_prefill_without_any_roof_is_the_typical_pitch():
    assert pitch_prefill(RECTANGLE, [], candidate=None).source == PitchSource.TYPICAL


def test_drawn_roofs_count_as_nearby_roofs():
    wing = drawn_faces(RECTANGLE, RoofType.GABLE, pitch=28, azimuths=(0, 180))
    roofs = add_drawn_roof([], RECTANGLE, wing)

    assert pitch_prefill(RECTANGLE, roofs, candidate=None).degrees == 28


# --- Overlap: never count a roof twice -----------------------------------------------


def google_building_at(
    *centres: LatLng, building_id: str = "b/google"
) -> BuildingInsights:
    return BuildingInsights(
        id=building_id,
        center=centres[0],
        bounding_box=None,
        imagery_quality="MEDIUM",
        imagery_date=None,
        whole_roof_area_m2=None,
        segments=[
            RoofSegment(pitch_degrees=20, azimuth_degrees=90, area_m2=30, center=c)
            for c in centres
        ],
    )


INSIDE = LatLng(latitude=52.10005, longitude=13.2001)
OUTSIDE = LatLng(latitude=52.1003, longitude=13.2001)  # ~28 m north of RECTANGLE


@pytest.mark.parametrize(
    ("point", "inside"),
    [
        (INSIDE, True),
        (OUTSIDE, False),
        (LatLng(latitude=52.10005, longitude=13.1999), False),  # just west of it
    ],
)
def test_point_in_outline(point, inside):
    assert point_in_outline(point, RECTANGLE) is inside


def test_point_in_l_shape_respects_the_missing_corner():
    l_shape = [
        SW,
        SE,
        LatLng(latitude=52.10005, longitude=13.2002),
        LatLng(latitude=52.10005, longitude=13.2001),
        LatLng(latitude=52.1001, longitude=13.2001),
        NW,
    ]
    missing_corner = LatLng(latitude=52.10008, longitude=13.20015)

    assert not point_in_outline(missing_corner, l_shape)
    assert point_in_outline(LatLng(latitude=52.10002, longitude=13.20015), l_shape)


def test_drawing_over_a_google_roof_is_detected():
    covered = google_building_at(INSIDE, OUTSIDE, building_id="b/covered")
    elsewhere = google_building_at(OUTSIDE, building_id="b/elsewhere")
    roofs = add_roof(add_roof([], elsewhere), covered)

    assert roofs_under_outline(roofs, RECTANGLE) == [1]


def test_drawing_over_a_drawn_roof_is_detected():
    smaller = [
        LatLng(latitude=52.10002, longitude=13.20005),
        LatLng(latitude=52.10002, longitude=13.20015),
        LatLng(latitude=52.10008, longitude=13.20015),
    ]
    faces = drawn_faces(smaller, RoofType.FLAT, pitch=0, azimuths=())
    roofs = add_drawn_roof([], smaller, faces)

    # Either shape around the other counts.
    assert roofs_under_outline(roofs, RECTANGLE) == [0]
    big = add_drawn_roof([], RECTANGLE, drawn_faces(RECTANGLE, RoofType.FLAT, 0, ()))
    assert roofs_under_outline(big, smaller) == [0]


def test_separate_drawn_roofs_do_not_overlap():
    north = [
        LatLng(latitude=p.latitude + 0.0003, longitude=p.longitude) for p in RECTANGLE
    ]
    roofs = add_drawn_roof([], north, drawn_faces(north, RoofType.FLAT, 0, ()))

    assert roofs_under_outline(roofs, RECTANGLE) == []


def test_google_roof_covered_by_a_drawing_is_detected():
    roofs = add_drawn_roof([], RECTANGLE, drawn_faces(RECTANGLE, RoofType.FLAT, 0, ()))

    assert drawn_roofs_covering(roofs, google_building_at(INSIDE)) == [0]
    assert drawn_roofs_covering(roofs, google_building_at(OUTSIDE)) == []
