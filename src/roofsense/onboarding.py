"""Onboarding business rules and orchestration. No UI code here.

Flow: locate_address() once, then look_up_roof_at() for the address point
(pre-selection) and again for every point the homeowner clicks on the map.
"""

import math

import httpx
from pydantic import BaseModel

from roofsense.google.geocoding import geocode, geocode_place
from roofsense.google.places import autocomplete_address
from roofsense.google.solar import find_closest_building
from roofsense.models import (
    AddressSuggestion,
    Bounds,
    BuildingInsights,
    GeocodedAddress,
    LatLng,
)

SUPPORTED_COUNTRY = "DE"
MIN_SUGGESTION_CHARS = 3  # fewer letters match too many places to be useful
EARTH_RADIUS_M = 6_371_000
# A click further than this outside the returned building means Google probably
# snapped to the nearest roof - the homeowner should double-check it's theirs.
OFF_ROOF_WARNING_M = 5


class EmptyAddressError(ValueError):
    """The homeowner submitted no address."""


class UnsupportedCountryError(Exception):
    """The address is outside the countries RoofSense supports."""


class RoofLookup(BaseModel):
    search_point: LatLng  # where we searched: the address or the homeowner's click
    building: BuildingInsights
    distance_m: float  # search point -> building centre
    distance_to_roof_m: float  # search point -> building outline; 0 = clicked on it
    from_address: bool = False  # searched at the address (True) or a click (False)

    @property
    def clicked_off_roof(self) -> bool:
        return self.distance_to_roof_m > OFF_ROOF_WARNING_M


def far_roof_note(lookup: RoofLookup, *, map_failed: bool = False) -> str | None:
    """What to say when Google's roof is some way from where we looked, else None.

    Google snaps to the nearest building, which can be a shed or a neighbour's
    roof, so the homeowner confirms it before it counts as theirs.
    """
    if not lookup.clicked_off_roof:
        return None
    metres = f"{lookup.distance_to_roof_m:.0f} m"
    if lookup.from_address:
        other_roof = (
            "use “Add a roof by hand”." if map_failed else "click your roof on the map."
        )
        return (
            f"We found the nearest roof {metres} from your address. Is it your "
            f"house? If not, {other_roof}"
        )
    return (
        "There's no roof data exactly where you clicked. This is the closest roof, "
        f"{metres} away. Make sure it's yours."
    )


def locate_address(client: httpx.Client, address: str, api_key: str) -> GeocodedAddress:
    address = address.strip()
    if not address:
        raise EmptyAddressError("Please enter an address.")

    return _supported(geocode(client, address, api_key))


def suggest_addresses(
    client: httpx.Client, text: str, api_key: str, session_token: str
) -> list[AddressSuggestion]:
    """Addresses in Germany matching what the homeowner typed so far."""
    text = text.strip()
    if len(text) < MIN_SUGGESTION_CHARS:
        return []
    return autocomplete_address(client, text, api_key, session_token)


def locate_place(client: httpx.Client, place_id: str, api_key: str) -> GeocodedAddress:
    """Locate a suggestion the homeowner picked."""
    return _supported(geocode_place(client, place_id, api_key))


def _supported(geocoded: GeocodedAddress) -> GeocodedAddress:
    # Suggestions are limited to Germany too, but this is the rule that counts.
    if geocoded.country_code != SUPPORTED_COUNTRY:
        raise UnsupportedCountryError(
            "RoofSense currently supports addresses in Germany only."
        )
    return geocoded


def look_up_roof_at(
    client: httpx.Client, point: LatLng, api_key: str, *, from_address: bool = False
) -> RoofLookup:
    building = find_closest_building(client, point.latitude, point.longitude, api_key)
    to_centre = distance_m(
        point.latitude,
        point.longitude,
        building.center.latitude,
        building.center.longitude,
    )
    to_roof = (
        distance_to_bounds_m(point, building.bounding_box)
        if building.bounding_box
        else to_centre
    )
    return RoofLookup(
        search_point=point,
        building=building,
        distance_m=to_centre,
        distance_to_roof_m=to_roof,
        from_address=from_address,
    )


def distance_to_bounds_m(point: LatLng, box: Bounds) -> float:
    """Metres from a point to the nearest edge of a box; 0 if the point is inside."""
    nearest_lat = min(max(point.latitude, box.sw.latitude), box.ne.latitude)
    nearest_lng = min(max(point.longitude, box.sw.longitude), box.ne.longitude)
    return distance_m(point.latitude, point.longitude, nearest_lat, nearest_lng)


def distance_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance in metres (haversine formula)."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = phi2 - phi1
    d_lambda = math.radians(lng2 - lng1)
    a = (
        math.sin(d_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    )
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(a))
