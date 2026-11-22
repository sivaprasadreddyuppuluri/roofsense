"""Google Solar API: coordinates -> roof data of the closest building."""

from datetime import date

import httpx
from pydantic import BaseModel, ConfigDict, ValidationError
from pydantic.alias_generators import to_camel

from roofsense.google import UnexpectedResponseError
from roofsense.google._http import get, parse, raise_for_status
from roofsense.models import Bounds, BuildingInsights, LatLng, RoofSegment

URL = "https://solar.googleapis.com/v1/buildingInsights:findClosest"
SERVICE = "Google Solar API"


class NoSolarDataError(Exception):
    """Google has no roof data for this location (normal for some rural areas)."""


# Private models mirroring Google's camelCase JSON; snake_case fields map via the alias generator.
class _GoogleModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel)


class _LatLng(_GoogleModel):
    latitude: float
    longitude: float


class _Bounds(_GoogleModel):
    sw: _LatLng
    ne: _LatLng


class _Date(_GoogleModel):
    year: int
    month: int
    day: int


class _Stats(_GoogleModel):
    area_meters2: float


class _Segment(_GoogleModel):
    pitch_degrees: float | None = None
    azimuth_degrees: float | None = None
    stats: _Stats
    center: _LatLng | None = None
    bounding_box: _Bounds | None = None


class _SolarPotential(_GoogleModel):
    whole_roof_stats: _Stats | None = None
    roof_segment_stats: list[_Segment] = []


class _Response(_GoogleModel):
    name: str
    center: _LatLng
    bounding_box: _Bounds | None = None
    imagery_quality: str
    imagery_date: _Date | None = None
    solar_potential: _SolarPotential | None = None


def find_closest_building(
    client: httpx.Client, latitude: float, longitude: float, api_key: str
) -> BuildingInsights:
    params = {
        "location.latitude": latitude,
        "location.longitude": longitude,
        # A minimum, not a filter: the best available quality is still returned.
        "requiredQuality": "LOW",
        "key": api_key,
    }
    response = get(client, URL, params, SERVICE)
    if response.status_code == 404:
        raise NoSolarDataError("No roof data available for this location.")
    raise_for_status(response, SERVICE)
    data = parse(response, _Response, SERVICE)

    try:
        return _to_building_insights(data)
    # e.g. pitch outside 0-90 or an invalid date.
    except (ValidationError, ValueError) as exc:
        raise UnexpectedResponseError(
            f"{SERVICE} returned implausible values."
        ) from exc


def _to_building_insights(data: _Response) -> BuildingInsights:
    potential = data.solar_potential or _SolarPotential()
    d = data.imagery_date
    return BuildingInsights(
        id=data.name,
        center=_to_lat_lng(data.center),
        bounding_box=_to_bounds(data.bounding_box),
        imagery_quality=data.imagery_quality,
        # Google uses 0 for "unknown" day/month.
        imagery_date=date(d.year, d.month, d.day) if d and d.month and d.day else None,
        whole_roof_area_m2=potential.whole_roof_stats.area_meters2
        if potential.whole_roof_stats
        else None,
        segments=[
            RoofSegment(
                pitch_degrees=s.pitch_degrees,
                azimuth_degrees=s.azimuth_degrees,
                area_m2=s.stats.area_meters2,
                center=_to_lat_lng(s.center) if s.center else None,
                bounding_box=_to_bounds(s.bounding_box),
            )
            for s in potential.roof_segment_stats
        ],
    )


def _to_lat_lng(point: _LatLng) -> LatLng:
    return LatLng(latitude=point.latitude, longitude=point.longitude)


def _to_bounds(box: _Bounds | None) -> Bounds | None:
    return Bounds(sw=_to_lat_lng(box.sw), ne=_to_lat_lng(box.ne)) if box else None
