"""Google Geocoding API: address -> coordinates and country."""

import httpx
from pydantic import BaseModel

from roofsense.google import GoogleApiError
from roofsense.google._http import get, parse, raise_for_status
from roofsense.models import GeocodedAddress

URL = "https://maps.googleapis.com/maps/api/geocode/json"
SERVICE = "Google Geocoding API"


class AddressNotFoundError(Exception):
    """Google found no location for the address."""


# Private models mirroring the parts of Google's response we use. Extra fields are ignored.
class _AddressComponent(BaseModel):
    short_name: str
    types: list[str]


class _Location(BaseModel):
    lat: float
    lng: float


class _Geometry(BaseModel):
    location: _Location
    location_type: str


class _Result(BaseModel):
    formatted_address: str
    address_components: list[_AddressComponent]
    geometry: _Geometry


class _Response(BaseModel):
    status: str
    results: list[_Result] = []
    error_message: str | None = None


def geocode(client: httpx.Client, address: str, api_key: str) -> GeocodedAddress:
    return _geocode(client, {"address": address, "key": api_key})


def geocode_place(client: httpx.Client, place_id: str, api_key: str) -> GeocodedAddress:
    """Geocode an address the homeowner picked from the suggestions."""
    return _geocode(client, {"place_id": place_id, "key": api_key})


def _geocode(client: httpx.Client, params: dict) -> GeocodedAddress:
    response = get(client, URL, params, SERVICE)
    raise_for_status(response, SERVICE)
    data = parse(response, _Response, SERVICE)

    # Geocoding reports errors in the JSON body with HTTP 200.
    if data.status == "ZERO_RESULTS":
        raise AddressNotFoundError("No location found for this address.")
    if data.status != "OK" or not data.results:
        detail = f": {data.error_message}" if data.error_message else "."
        raise GoogleApiError(f"{SERVICE} returned status {data.status}{detail}")

    # TODO(later milestone): handle ambiguous addresses with several results.
    first = data.results[0]
    country = next(
        (c.short_name for c in first.address_components if "country" in c.types), None
    )
    return GeocodedAddress(
        formatted_address=first.formatted_address,
        country_code=country,
        latitude=first.geometry.location.lat,
        longitude=first.geometry.location.lng,
        location_type=first.geometry.location_type,
    )
