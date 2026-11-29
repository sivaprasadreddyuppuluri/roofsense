import httpx
import pytest
from conftest import API_KEY, mock_client

from roofsense.google.solar import NoSolarDataError
from roofsense.models import Bounds, LatLng
from roofsense.onboarding import (
    OFF_ROOF_WARNING_M,
    EmptyAddressError,
    UnsupportedCountryError,
    distance_m,
    distance_to_bounds_m,
    far_roof_note,
    locate_address,
    locate_place,
    look_up_roof_at,
    suggest_addresses,
)

CLICKED_POINT = LatLng(latitude=52.1, longitude=13.2)


def recording_client(response: httpx.Response, called_hosts: list[str]):
    def handler(request: httpx.Request) -> httpx.Response:
        called_hosts.append(request.url.host)
        return response

    return mock_client(handler)


# --- Step 1: address -----------------------------------------------------------


def test_german_address_is_located(load_json):
    called_hosts: list[str] = []
    client = recording_client(
        httpx.Response(200, json=load_json("geocode_de.json")), called_hosts
    )

    address = locate_address(client, "Musterstraße 1, Musterstadt", API_KEY)

    assert address.country_code == "DE"
    assert called_hosts == ["maps.googleapis.com"]  # geocoding only, no Solar call


@pytest.mark.parametrize("country_code", ["AT", "FR", None])
def test_non_german_address_is_rejected(load_json, country_code):
    data = load_json("geocode_at.json")
    components = data["results"][0]["address_components"]
    country = next(c for c in components if "country" in c["types"])
    if country_code is None:
        components.remove(country)
    else:
        country["short_name"] = country_code
    client = mock_client(lambda request: httpx.Response(200, json=data))

    with pytest.raises(UnsupportedCountryError):
        locate_address(client, "Mustergasse 1, Wien", API_KEY)


@pytest.mark.parametrize("address", ["", "   "])
def test_blank_address_is_rejected_without_calling_any_api(address):
    called_hosts: list[str] = []
    client = recording_client(httpx.Response(500), called_hosts)

    with pytest.raises(EmptyAddressError):
        locate_address(client, address, API_KEY)

    assert called_hosts == []


# --- Step 2: roof at a point (the address, or where the homeowner clicked) ------


def test_roof_is_looked_up_at_point(load_json):
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=load_json("solar_building.json"))

    lookup = look_up_roof_at(mock_client(handler), CLICKED_POINT, API_KEY)

    assert requests[0].url.params["location.latitude"] == "52.1"
    assert requests[0].url.params["location.longitude"] == "13.2"
    assert lookup.search_point == CLICKED_POINT
    assert len(lookup.building.segments) == 2
    # Point (52.1, 13.2) vs building centre (52.10005, 13.20003): ~5.9 m apart.
    assert lookup.distance_m == pytest.approx(5.9, abs=0.1)


def test_point_without_building_raises_no_solar_data():
    body = {"error": {"code": 404, "status": "NOT_FOUND"}}
    client = mock_client(lambda request: httpx.Response(404, json=body))

    with pytest.raises(NoSolarDataError):
        look_up_roof_at(client, CLICKED_POINT, API_KEY)


# --- Distance -------------------------------------------------------------------


def test_distance_of_one_degree_latitude():
    assert distance_m(52.0, 13.0, 53.0, 13.0) == pytest.approx(111_195, abs=1)


def test_distance_to_same_point_is_zero():
    assert distance_m(52.1, 13.2, 52.1, 13.2) == 0


# --- Did the homeowner click on the roof, or did Google snap to the nearest one? ---

# Fixture building box: sw (52.09995, 13.19990), ne (52.10015, 13.20016).
BOX = Bounds(
    sw=LatLng(latitude=52.09995, longitude=13.19990),
    ne=LatLng(latitude=52.10015, longitude=13.20016),
)


def test_point_inside_box_is_zero_metres_away():
    assert distance_to_bounds_m(LatLng(latitude=52.1, longitude=13.2), BOX) == 0


def test_point_north_of_box_measures_to_nearest_edge():
    point = LatLng(latitude=52.10025, longitude=13.2)  # 0.0001° north of the box

    assert distance_to_bounds_m(point, BOX) == pytest.approx(11.1, abs=0.1)


def test_point_diagonally_outside_box_measures_to_nearest_corner():
    point = LatLng(latitude=52.10025, longitude=13.20026)  # north-east of the corner

    expected = distance_m(52.10025, 13.20026, 52.10015, 13.20016)
    assert distance_to_bounds_m(point, BOX) == pytest.approx(expected)


def lookup_at(load_json, point: LatLng, *, from_address: bool = False):
    client = mock_client(
        lambda request: httpx.Response(200, json=load_json("solar_building.json"))
    )
    return look_up_roof_at(client, point, API_KEY, from_address=from_address)


def test_click_on_the_roof_is_not_flagged(load_json):
    lookup = lookup_at(load_json, LatLng(latitude=52.1, longitude=13.2))

    assert lookup.distance_to_roof_m == 0
    assert not lookup.clicked_off_roof


def test_click_4_metres_outside_the_roof_is_not_flagged(load_json):
    lookup = lookup_at(load_json, LatLng(latitude=52.100186, longitude=13.2))

    assert lookup.distance_to_roof_m == pytest.approx(4.0, abs=0.1)
    assert not lookup.clicked_off_roof


def test_click_more_than_5_metres_outside_the_roof_is_flagged(load_json):
    lookup = lookup_at(load_json, LatLng(latitude=52.10025, longitude=13.2))

    assert lookup.clicked_off_roof


def test_threshold_is_5_metres():
    assert OFF_ROOF_WARNING_M == 5


def test_building_without_box_falls_back_to_centre_distance(load_json):
    data = load_json("solar_building.json")
    del data["boundingBox"]
    client = mock_client(lambda request: httpx.Response(200, json=data))

    lookup = look_up_roof_at(client, CLICKED_POINT, API_KEY)

    assert lookup.distance_to_roof_m == pytest.approx(lookup.distance_m)


# --- Address suggestions -------------------------------------------------------


@pytest.mark.parametrize("text", ["", "  ", "Mu", " Mu "])
def test_no_suggestions_before_three_characters_and_no_api_call(text):
    called_hosts: list[str] = []
    client = recording_client(httpx.Response(200, json={}), called_hosts)

    assert suggest_addresses(client, text, API_KEY, "session") == []
    assert called_hosts == []


def test_suggestions_from_three_characters(load_json):
    called_hosts: list[str] = []
    client = recording_client(
        httpx.Response(200, json=load_json("places_autocomplete_de.json")), called_hosts
    )

    suggestions = suggest_addresses(client, " Mus ", API_KEY, "session")

    assert len(suggestions) == 2
    assert called_hosts == ["places.googleapis.com"]


def test_chosen_suggestion_is_located(load_json):
    client = mock_client(
        lambda request: httpx.Response(200, json=load_json("geocode_de.json"))
    )

    address = locate_place(client, "FICTIONAL_PLACE_1", API_KEY)

    assert address.formatted_address == "Musterstraße 1, 12345 Musterstadt, Germany"


def test_chosen_suggestion_outside_germany_is_still_rejected(load_json):
    """Suggestions are limited to Germany, but we don't rely on that alone."""
    client = mock_client(
        lambda request: httpx.Response(200, json=load_json("geocode_at.json"))
    )

    with pytest.raises(UnsupportedCountryError):
        locate_place(client, "FICTIONAL_PLACE_AT", API_KEY)


# --- A roof found some way from where we looked: ask before using it ----------------

FAR = LatLng(latitude=52.10025, longitude=13.2)  # about 11 m outside the roof
NEAR = LatLng(latitude=52.1, longitude=13.2)  # on the roof


def test_far_roof_from_the_address_asks_whether_it_is_the_house(load_json):
    note = far_roof_note(lookup_at(load_json, FAR, from_address=True))

    assert note == (
        "We found the nearest roof 11 m from your address. Is it your house? "
        "If not, click your roof on the map."
    )


def test_far_roof_from_a_click_says_where_the_closest_roof_is(load_json):
    note = far_roof_note(lookup_at(load_json, FAR))

    assert note == (
        "There's no roof data exactly where you clicked. This is the closest roof, "
        "11 m away. Make sure it's yours."
    )


def test_far_roof_without_a_map_points_to_adding_it_by_hand(load_json):
    note = far_roof_note(lookup_at(load_json, FAR, from_address=True), map_failed=True)

    assert note == (
        "We found the nearest roof 11 m from your address. Is it your house? "
        "If not, use “Add a roof by hand”."
    )


@pytest.mark.parametrize("from_address", [True, False])
def test_roof_at_the_point_needs_no_note(load_json, from_address):
    assert far_roof_note(lookup_at(load_json, NEAR, from_address=from_address)) is None
