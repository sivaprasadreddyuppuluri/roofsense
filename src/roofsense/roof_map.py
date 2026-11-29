"""Streamlit wrapper for the roof map component (Google Maps JavaScript API).

The JavaScript lives in roof_map.js; this module passes it the data to draw and
turns its events into RoofSense models.
"""

from pathlib import Path

from pydantic import BaseModel
from streamlit.components.v2 import component

from roofsense.map_data import (
    MapLayers,
    Point,
    parse_click,
    parse_face_click,
    parse_outline,
)
from roofsense.models import LatLng

# isolate_styles=False: Google Maps adds its CSS to the page <head>, which a
# style-isolated (Shadow DOM) component can't see.
_ROOF_MAP = component(
    "roofsense_roof_map",
    js=Path(__file__).with_name("roof_map.js").read_text(encoding="utf-8"),
    isolate_styles=False,
)


class MapEvents(BaseModel):
    click: LatLng | None = None  # the homeowner clicked the map
    outline: list[LatLng] | None = None  # the homeowner finished drawing a roof
    failed: bool = False  # the map couldn't load (blocked, or the browser key rejected)
    face: tuple[str, int] | None = None  # (roof, index) of a clicked Google face


def roof_map(
    *,
    browser_key: str,
    center: LatLng,
    zoom: int,
    layers: MapLayers,
    height: int,
    key: str,
) -> MapEvents:
    """Show the satellite map. Center and zoom only apply when the map is created."""
    result = _ROOF_MAP(
        key=key,
        data={
            "browser_key": browser_key,
            "center": Point.of(center).model_dump(),
            "zoom": zoom,
            "height": height,
            "layers": layers.to_data(),
        },
        on_click_change=lambda: None,
        on_outline_change=lambda: None,
        on_failed_change=lambda: None,
        on_face_change=lambda: None,
    )
    return MapEvents(
        click=parse_click(result.click),
        outline=parse_outline(result.outline),
        failed=result.failed is True,
        face=parse_face_click(result.face),
    )
