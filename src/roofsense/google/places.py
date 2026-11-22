"""Google Places API (New) Autocomplete: address suggestions while typing.

Suggestions are limited to Germany. A session token groups one homeowner's
keystrokes into one search session, as Google recommends for billing.
"""

import httpx
from pydantic import BaseModel

from roofsense.google._http import parse, raise_for_status, send
from roofsense.models import AddressSuggestion

URL = "https://places.googleapis.com/v1/places:autocomplete"
SERVICE = "Google Places API"
REGION = "de"
# Buildings and streets only; without this Google also suggests businesses.
ADDRESS_TYPES = ["street_address", "premise", "subpremise", "route"]


# Private models mirroring the parts of Google's response we use.
class _Text(BaseModel):
    text: str


class _PlacePrediction(BaseModel):
    placeId: str
    text: _Text


class _Suggestion(BaseModel):
    placePrediction: _PlacePrediction | None = None  # None: a search-term suggestion


class _Response(BaseModel):
    suggestions: list[_Suggestion] = []  # Google omits the field when nothing matches


def autocomplete_address(
    client: httpx.Client, text: str, api_key: str, session_token: str
) -> list[AddressSuggestion]:
    body = {
        "input": text,
        "includedRegionCodes": [REGION],
        "includedPrimaryTypes": ADDRESS_TYPES,
        "languageCode": REGION,  # German place names, as homeowners type them
        "sessionToken": session_token,
    }
    response = send(client, "POST", URL, {"key": api_key}, SERVICE, json=body)
    raise_for_status(response, SERVICE)
    data = parse(response, _Response, SERVICE)
    return [
        AddressSuggestion(place_id=p.placeId, text=p.text.text)
        for s in data.suggestions
        if (p := s.placePrediction)
    ]
