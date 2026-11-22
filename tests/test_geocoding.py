import httpx
import pytest
from conftest import API_KEY, mock_client

from roofsense.google import GoogleApiError, UnexpectedResponseError
from roofsense.google.geocoding import AddressNotFoundError, geocode, geocode_place
from roofsense.models import GeocodedAddress


def test_german_address_is_geocoded(load_json):
    client = mock_client(
        lambda request: httpx.Response(200, json=load_json("geocode_de.json"))
    )

    result = geocode(client, "Musterstraße 1, Musterstadt", API_KEY)

    assert result == GeocodedAddress(
        formatted_address="Musterstraße 1, 12345 Musterstadt, Germany",
        country_code="DE",
        latitude=52.1,
        longitude=13.2,
        location_type="ROOFTOP",
    )


def test_address_with_umlauts_is_url_encoded(load_json):
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=load_json("geocode_de.json"))

    geocode(mock_client(handler), "Weißdornweg 3, Müllerstadt", API_KEY)

    url = requests[0].url
    assert url.params["address"] == "Weißdornweg 3, Müllerstadt"
    assert "Wei%C3%9Fdornweg" in str(url)  # ß percent-encoded, not sent raw
    assert url.params["key"] == API_KEY


def test_unknown_address_raises_not_found():
    client = mock_client(
        lambda request: httpx.Response(
            200, json={"status": "ZERO_RESULTS", "results": []}
        )
    )

    with pytest.raises(AddressNotFoundError):
        geocode(client, "Nowhere 999", API_KEY)


@pytest.mark.parametrize(
    "status", ["REQUEST_DENIED", "OVER_QUERY_LIMIT", "UNKNOWN_ERROR"]
)
def test_api_error_status_raises_service_error(status):
    body = {"status": status, "results": [], "error_message": "Something went wrong."}
    client = mock_client(lambda request: httpx.Response(200, json=body))

    with pytest.raises(GoogleApiError, match=status):
        geocode(client, "Musterstraße 1", API_KEY)


def test_http_error_raises_service_error_without_leaking_key():
    client = mock_client(
        lambda request: httpx.Response(503, text="Service Unavailable")
    )

    with pytest.raises(GoogleApiError) as excinfo:
        geocode(client, "Musterstraße 1", API_KEY)

    assert API_KEY not in str(excinfo.value)


def test_network_failure_raises_service_error_without_leaking_key():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout(f"timed out calling {request.url}", request=request)

    with pytest.raises(GoogleApiError) as excinfo:
        geocode(mock_client(handler), "Musterstraße 1", API_KEY)

    assert API_KEY not in str(excinfo.value)


def test_non_json_response_raises_unexpected_response():
    client = mock_client(lambda request: httpx.Response(200, text="<html>Error</html>"))

    with pytest.raises(UnexpectedResponseError):
        geocode(client, "Musterstraße 1", API_KEY)


def test_result_missing_geometry_raises_unexpected_response(load_json):
    data = load_json("geocode_de.json")
    del data["results"][0]["geometry"]
    client = mock_client(lambda request: httpx.Response(200, json=data))

    with pytest.raises(UnexpectedResponseError):
        geocode(client, "Musterstraße 1", API_KEY)


def test_chosen_suggestion_is_geocoded_by_place_id(load_json):
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=load_json("geocode_de.json"))

    result = geocode_place(mock_client(handler), "FICTIONAL_PLACE_1", API_KEY)

    assert requests[0].url.params["place_id"] == "FICTIONAL_PLACE_1"
    assert "address" not in requests[0].url.params
    assert result.country_code == "DE"
