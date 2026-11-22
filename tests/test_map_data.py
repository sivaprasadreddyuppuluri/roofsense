import pytest

from roofsense.map_data import (
    CANDIDATE_COLOUR,
    ROOF_COLOURS,
    map_layers,
    parse_click,
    parse_outline,
    roof_colour,
)
from roofsense.models import BuildingInsights, LatLng, RoofSegment
from roofsense.outline import RoofType, add_drawn_roof, drawn_faces
from roofsense.roofs import add_roof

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


# --- Layers ------------------------------------------------------------------------


def test_added_roof_faces_become_arrows_in_the_roof_colour():
    layers = map_layers(add_roof([], building()), candidate=None, click=None)

    sloped, flat = layers.markers
    assert (sloped.lat, sloped.lng) == (52.10001, 13.20001)
    assert sloped.rotation == 260
    assert sloped.directional
    assert sloped.label == "1 · W 18°"  # roof number, so the map matches the list
    assert sloped.colour == ROOF_COLOURS[0]
    assert not flat.directional
    assert flat.rotation == 0
    assert flat.label == "1 · flat"


def test_roof_colours_cycle():
    assert roof_colour(0) == ROOF_COLOURS[0]
    assert roof_colour(len(ROOF_COLOURS)) == ROOF_COLOURS[0]


def test_faces_without_a_map_position_are_skipped():
    no_centre = RoofSegment(pitch_degrees=30, azimuth_degrees=180, area_m2=20)

    layers = map_layers(
        add_roof([], building("buildings/x", no_centre)), candidate=None, click=None
    )

    assert layers.markers == []


def test_drawn_roof_has_outline_and_arrows():
    faces = drawn_faces(RECTANGLE, RoofType.GABLE, pitch=30, azimuths=(0, 180))
    roofs = add_drawn_roof([], RECTANGLE, faces)

    layers = map_layers(roofs, candidate=None, click=None)

    assert len(layers.outlines) == 1
    assert layers.outlines[0].colour == ROOF_COLOURS[0]
    assert [(p.lat, p.lng) for p in layers.outlines[0].points] == [
        (p.latitude, p.longitude) for p in RECTANGLE
    ]
    assert [m.label for m in layers.markers] == ["1 · N 30°", "1 · S 30°"]


def test_candidate_is_drawn_in_its_own_colour_with_the_click_point():
    layers = map_layers([], candidate=building(), click=CLICK)

    assert {m.colour for m in layers.markers} == {CANDIDATE_COLOUR}
    assert [m.label for m in layers.markers] == ["W 18°", "flat"]  # not numbered yet
    assert (layers.click.lat, layers.click.lng) == (52.1, 13.2)


def test_candidate_already_added_is_not_drawn_twice():
    roofs = add_roof([], building())

    layers = map_layers(roofs, candidate=building(), click=CLICK)

    assert len(layers.markers) == 2
    assert {m.colour for m in layers.markers} == {ROOF_COLOURS[0]}


def test_layers_serialise_to_plain_json_data():
    data = map_layers(add_roof([], building()), candidate=None, click=None).to_data()

    assert data["markers"][0] == {
        "lat": 52.10001,
        "lng": 13.20001,
        "rotation": 260,
        "directional": True,
        "label": "1 · W 18°",
        "colour": ROOF_COLOURS[0],
    }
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
    assert CANDIDATE_COLOUR not in ROOF_COLOURS
