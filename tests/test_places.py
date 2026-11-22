import json

import httpx
import pytest
from conftest import API_KEY, mock_client

from roofsense.google import GoogleApiError, UnexpectedResponseError
from roofsense.google.places import autocomplete_address
from roofsense.models import AddressSuggestion

SESSION = "fictional-session-token"


def test_suggestions_are_place_predictions_only(load_json):
    client = mock_client(
        lambda request: httpx.Response(
            200, json=load_json("places_autocomplete_de.json")
        )
    )

    suggestions = autocomplete_address(client, "Muster", API_KEY, SESSION)

    assert suggestions == [
        AddressSuggestion(
            place_id="FICTIONAL_PLACE_1",
            text="Musterstraße 1, 12345 Musterstadt, Deutschland",
        ),
        AddressSuggestion(
            place_id="FICTIONAL_PLACE_2",
            text="Musterweg, 54321 Beispielhausen, Deutschland",
        ),
    ]  # the query prediction (a search term, not a place) is left out


def test_request_is_limited_to_germany_and_grouped_by_session(load_json):
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=load_json("places_autocomplete_de.json"))

    autocomplete_address(mock_client(handler), "Weißdorn", API_KEY, SESSION)

    request = requests[0]
    assert request.method == "POST"
    assert request.url.host == "places.googleapis.com"
    assert request.url.params["key"] == API_KEY
    body = json.loads(request.content)
    assert body["input"] == "Weißdorn"
    assert body["includedRegionCodes"] == ["de"]
    assert body["sessionToken"] == SESSION
    # Addresses and streets only - no businesses (found in the spike)
    assert body["includedPrimaryTypes"] == [
        "street_address",
        "premise",
        "subpremise",
        "route",
    ]


def test_no_matches_is_an_empty_list():
    client = mock_client(lambda request: httpx.Response(200, json={}))

    assert autocomplete_address(client, "Xyzzy", API_KEY, SESSION) == []


def test_api_not_enabled_raises_without_leaking_the_key():
    body = {"error": {"code": 403, "message": "Permission denied on the service."}}
    client = mock_client(lambda request: httpx.Response(403, json=body))

    with pytest.raises(GoogleApiError, match="403") as exc:
        autocomplete_address(client, "Muster", API_KEY, SESSION)

    assert API_KEY not in str(exc.value)


def test_unexpected_response_format():
    client = mock_client(lambda request: httpx.Response(200, json={"suggestions": 5}))

    with pytest.raises(UnexpectedResponseError):
        autocomplete_address(client, "Muster", API_KEY, SESSION)
