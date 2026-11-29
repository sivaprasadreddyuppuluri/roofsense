import pytest

from roofsense.map_data import (
    CANDIDATE,
    ROOF_COLOURS,
    map_layers,
    parse_click,
    parse_face_click,
    parse_outline,
    roof_colour,
)
from roofsense.models import BuildingInsights, LatLng, RoofSegment
from roofsense.outline import RoofType, add_drawn_roof, drawn_faces
from roofsense.roofs import add_roof, toggle_face

CLICK = LatLng(latitude=52.1, longitude=13.2)


def building(building_id: str = "buildings/house", *segments: RoofSegment):
    if not segments:
        segments = (
            RoofSegment(
                pitch_degrees=18,
                azimuth_degrees=260,
                area_m2=20,
                center=LatLng(latitude=52.10001, longitude=13.20001),
            ),
            RoofSegment(
                pitch_degrees=3,
                azimuth_degrees=90,
                area_m2=10,
                center=LatLng(latitude=52.10002, longitude=13.20002),
            ),
        )
    return BuildingInsights(
        id=building_id,
        center=CLICK,
        bounding_box=None,
        imagery_quality="HIGH",
        imagery_date=None,
        whole_roof_area_m2=None,
        segments=list(segments),
    )


RECTANGLE = [
    LatLng(latitude=52.1, longitude=13.2),
    LatLng(latitude=52.1, longitude=13.2002),
    LatLng(latitude=52.1001, longitude=13.2002),
    LatLng(latitude=52.1001, longitude=13.2),
]


def face(pitch=30.0, azimuth=180.0):
    return RoofSegment(
        pitch_degrees=pitch,
        azimuth_degrees=azimuth,
        area_m2=20,
        center=LatLng(latitude=52.1, longitude=13.2),
    )


# --- Layers ------------------------------------------------------------------------


def test_added_roof_faces_are_labels_in_the_roof_colour():
    roof_building = building("buildings/house", face(azimuth=240), face(pitch=3))

    layers = map_layers(add_roof([], roof_building), candidate=None, click=None)

    sloped, flat = layers.faces
    assert (sloped.lat, sloped.lng) == (52.1, 13.2)
    assert sloped.label == "1 · SW 30°"  # roof number, so the map matches the list
    assert (sloped.rotation, sloped.directional) == (240, True)
    assert sloped.colour == ROOF_COLOURS[0]
    assert (sloped.roof, sloped.index, sloped.clickable) == ("buildings/house", 0, True)
    assert not sloped.excluded
    assert (flat.label, flat.directional) == ("1 · flat", False)


def test_excluded_faces_are_marked():
    roofs = [toggle_face(add_roof([], building("buildings/house", face()))[0], 0)]

    (label,) = map_layers(roofs, candidate=None, click=None).faces

    assert label.excluded


def test_roof_colours_cycle():
    assert roof_colour(0) == ROOF_COLOURS[0]
    assert roof_colour(len(ROOF_COLOURS)) == ROOF_COLOURS[0]


def test_faces_without_a_map_position_are_skipped():
    no_centre = RoofSegment(pitch_degrees=30, azimuth_degrees=180, area_m2=20)

    layers = map_layers(
        add_roof([], building("buildings/x", no_centre, face())),
        candidate=None,
        click=None,
    )

    (label,) = layers.faces  # the face without a centre has nowhere to go
    assert label.index == 1


def test_drawn_roof_has_outline_and_faces_that_cannot_be_excluded():
    faces = drawn_faces(RECTANGLE, RoofType.GABLE, pitch=30, azimuths=(0, 180))
    roofs = add_drawn_roof([], RECTANGLE, faces)

    layers = map_layers(roofs, candidate=None, click=None)

    assert len(layers.outlines) == 1
    assert layers.outlines[0].colour == ROOF_COLOURS[0]
    assert [(p.lat, p.lng) for p in layers.outlines[0].points] == [
        (p.latitude, p.longitude) for p in RECTANGLE
    ]
    assert [f.label for f in layers.faces] == ["1 · N 30°", "1 · S 30°"]
    assert not any(f.clickable for f in layers.faces)  # own faces are deleted instead


def test_candidate_is_drawn_in_the_colour_it_will_get_with_the_click_point():
    layers = map_layers([], candidate=building(), click=CLICK, candidate_excluded={1})

    assert {f.colour for f in layers.faces} == {roof_colour(0)}  # the next roof's
    assert [f.label for f in layers.faces] == ["W 18°", "flat"]  # not numbered yet
    assert [(f.roof, f.index) for f in layers.faces] == [
        (CANDIDATE, 0),
        (CANDIDATE, 1),
    ]
    assert [f.excluded for f in layers.faces] == [False, True]
    assert (layers.click.lat, layers.click.lng) == (52.1, 13.2)


def test_candidate_takes_the_colour_after_the_added_roofs():
    roofs = add_roof([], building("buildings/garage"))

    layers = map_layers(roofs, candidate=building(), click=CLICK)

    assert [f.colour for f in layers.faces if f.roof == CANDIDATE] == [
        roof_colour(1),
        roof_colour(1),
    ]


def test_candidate_already_added_is_not_drawn_twice():
    roofs = add_roof([], building())

    layers = map_layers(roofs, candidate=building(), click=CLICK)

    assert len(layers.faces) == 2
    assert {f.colour for f in layers.faces} == {ROOF_COLOURS[0]}


def test_layers_serialise_to_plain_json_data():
    data = map_layers(add_roof([], building()), candidate=None, click=None).to_data()

    face = data["faces"][0]
    assert "points" not in face  # labels only: Google gives no face outlines
    assert face["label"] == "1 · W 18°"
    assert (face["roof"], face["index"], face["excluded"]) == (
        "buildings/house",
        0,
        False,
    )
    assert data["click"] is None


# --- Events from the browser -----------------------------------------------------


def test_click_event_becomes_a_point():
    assert parse_click({"lat": 52.1, "lng": 13.2}) == CLICK


@pytest.mark.parametrize(
    "value", [None, {}, {"lat": "x", "lng": 13.2}, {"lat": 95, "lng": 13.2}, "oops"]
)
def test_missing_or_invalid_click_is_ignored(value):
    assert parse_click(value) is None


def test_outline_event_becomes_corners():
    value = [{"lat": p.latitude, "lng": p.longitude} for p in RECTANGLE]

    assert parse_outline(value) == RECTANGLE


@pytest.mark.parametrize(
    "value",
    [
        None,
        [],
        [{"lat": 52.1, "lng": 13.2}, {"lat": 52.2, "lng": 13.3}],  # only 2 corners
        [{"lat": 52.1}, {"lat": 52.2, "lng": 13.3}, {"lat": 52.3, "lng": 13.4}],
    ],
)
def test_invalid_outline_is_ignored(value):
    assert parse_outline(value) is None


def test_enough_distinct_colours_for_a_typical_property():
    assert len(set(ROOF_COLOURS)) >= 10


def test_face_click_event_names_roof_and_face():
    assert parse_face_click({"roof": "buildings/house", "index": 1}) == (
        "buildings/house",
        1,
    )


@pytest.mark.parametrize(
    "value",
    [None, {}, {"roof": "x"}, {"roof": 1, "index": "a"}, {"roof": "x", "index": -1}],
)
def test_missing_or_invalid_face_click_is_ignored(value):
    assert parse_face_click(value) is None
