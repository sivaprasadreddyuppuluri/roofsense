from datetime import date

import httpx
import pytest
from conftest import API_KEY, mock_client

from roofsense.google import GoogleApiError, UnexpectedResponseError
from roofsense.google.solar import NoSolarDataError, find_closest_building
from roofsense.models import Bounds, LatLng

NOT_FOUND_BODY = {
    "error": {
        "code": 404,
        "message": "Requested entity was not found.",
        "status": "NOT_FOUND",
    }
}


def test_building_insights_are_parsed(load_json):
    client = mock_client(
        lambda request: httpx.Response(200, json=load_json("solar_building.json"))
    )

    building = find_closest_building(client, 52.1, 13.2, API_KEY)

    assert building.imagery_quality == "MEDIUM"
    assert building.imagery_date == date(2022, 7, 19)
    assert building.center == LatLng(latitude=52.10005, longitude=13.20003)
    assert building.whole_roof_area_m2 == 120.5
    assert building.id == "buildings/FICTIONAL_BUILDING_ID"
    assert [
        (s.pitch_degrees, s.azimuth_degrees, s.area_m2) for s in building.segments
    ] == [
        (35.2, 180.4, 60.1),
        (35.0, 0.3, 60.4),
    ]


def test_request_accepts_lowest_imagery_quality(load_json):
    """requiredQuality is a minimum: LOW still returns HIGH data where it exists (Milestone 0 finding)."""
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=load_json("solar_building.json"))

    find_closest_building(mock_client(handler), 52.1, 13.2, API_KEY)

    params = requests[0].url.params
    assert params["requiredQuality"] == "LOW"
    assert params["location.latitude"] == "52.1"
    assert params["location.longitude"] == "13.2"


def test_no_coverage_raises_no_solar_data():
    client = mock_client(lambda request: httpx.Response(404, json=NOT_FOUND_BODY))

    with pytest.raises(NoSolarDataError):
        find_closest_building(client, 52.1, 13.2, API_KEY)


def test_segment_without_pitch_or_azimuth_is_kept_as_missing(load_json):
    data = load_json("solar_building.json")
    segment = data["solarPotential"]["roofSegmentStats"][0]
    del segment["pitchDegrees"], segment["azimuthDegrees"]
    client = mock_client(lambda request: httpx.Response(200, json=data))

    building = find_closest_building(client, 52.1, 13.2, API_KEY)

    segment = building.segments[0]
    assert (segment.pitch_degrees, segment.azimuth_degrees) == (None, None)
    assert segment.area_m2 == 60.1


def test_building_without_solar_potential_has_no_segments(load_json):
    data = load_json("solar_building.json")
    del data["solarPotential"]
    client = mock_client(lambda request: httpx.Response(200, json=data))

    building = find_closest_building(client, 52.1, 13.2, API_KEY)

    assert building.segments == []
    assert building.whole_roof_area_m2 is None


def test_response_missing_center_raises_unexpected_response(load_json):
    data = load_json("solar_building.json")
    del data["center"]
    client = mock_client(lambda request: httpx.Response(200, json=data))

    with pytest.raises(UnexpectedResponseError):
        find_closest_building(client, 52.1, 13.2, API_KEY)


def test_out_of_range_pitch_raises_unexpected_response(load_json):
    data = load_json("solar_building.json")
    data["solarPotential"]["roofSegmentStats"][0]["pitchDegrees"] = 120
    client = mock_client(lambda request: httpx.Response(200, json=data))

    with pytest.raises(UnexpectedResponseError):
        find_closest_building(client, 52.1, 13.2, API_KEY)


def test_permission_error_raises_service_error_with_google_message_but_no_key():
    body = {
        "error": {
            "code": 403,
            "message": "Solar API has not been used in project 123.",
            "status": "PERMISSION_DENIED",
        }
    }
    client = mock_client(lambda request: httpx.Response(403, json=body))

    with pytest.raises(GoogleApiError, match="has not been used") as excinfo:
        find_closest_building(client, 52.1, 13.2, API_KEY)

    assert API_KEY not in str(excinfo.value)


def test_network_failure_raises_service_error_without_leaking_key():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout(f"timed out calling {request.url}", request=request)

    with pytest.raises(GoogleApiError) as excinfo:
        find_closest_building(mock_client(handler), 52.1, 13.2, API_KEY)

    assert API_KEY not in str(excinfo.value)


def test_bounding_box_is_parsed(load_json):
    client = mock_client(
        lambda request: httpx.Response(200, json=load_json("solar_building.json"))
    )

    building = find_closest_building(client, 52.1, 13.2, API_KEY)

    assert building.bounding_box == Bounds(
        sw=LatLng(latitude=52.09995, longitude=13.19990),
        ne=LatLng(latitude=52.10015, longitude=13.20016),
    )


def test_missing_bounding_box_is_none(load_json):
    data = load_json("solar_building.json")
    del data["boundingBox"]
    client = mock_client(lambda request: httpx.Response(200, json=data))

    building = find_closest_building(client, 52.1, 13.2, API_KEY)

    assert building.bounding_box is None


def test_each_segment_has_its_own_bounding_box(load_json):
    client = mock_client(
        lambda request: httpx.Response(200, json=load_json("solar_building.json"))
    )

    building = find_closest_building(client, 52.1, 13.2, API_KEY)

    assert building.segments[1].bounding_box == Bounds(
        sw=LatLng(latitude=52.10005, longitude=13.19990),
        ne=LatLng(latitude=52.10015, longitude=13.20016),
    )


def test_response_without_building_id_raises_unexpected_response(load_json):
    data = load_json("solar_building.json")
    del data["name"]
    client = mock_client(lambda request: httpx.Response(200, json=data))

    with pytest.raises(UnexpectedResponseError):
        find_closest_building(client, 52.1, 13.2, API_KEY)


def test_each_segment_has_its_centre(load_json):
    client = mock_client(
        lambda request: httpx.Response(200, json=load_json("solar_building.json"))
    )

    building = find_closest_building(client, 52.1, 13.2, API_KEY)

    assert building.segments[0].center == LatLng(latitude=52.10003, longitude=13.20003)
