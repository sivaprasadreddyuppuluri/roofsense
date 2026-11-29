"""Replaces Google's APIs with fictional fixtures in the app the browser tests start.

Python imports `sitecustomize` automatically at startup when its folder is on
PYTHONPATH; the e2e fixture puts this folder there for the Streamlit process only.
That way the tests run the real `src/roofsense/app.py`, unchanged (so Streamlit
also serves its real `static/` folder), with no API key or network access.
"""

import json
from pathlib import Path

import httpx

FIXTURES = Path(__file__).parents[2] / "fixtures"

# Which fixture answers which Google API (by host name).
RESPONSES = {
    "maps.googleapis.com": "geocode_de.json",
    "places.googleapis.com": "places_autocomplete_de.json",
    "solar.googleapis.com": "solar_building.json",
}


# Fictional addresses that make the fake answer differently (browser tests type them).
OUTSIDE_GERMANY = "1010 Wien"  # geocodes to Austria (AC2)
GOOGLE_DOWN = "Störungsweg"  # the address lookup answers HTTP 503 (AC12)
SOLAR_DOWN = "Dachstörung"  # the address is found, the roof lookup answers 503 (AC12)
SOLAR_DOWN_LATITUDE = "50.0001"  # where SOLAR_DOWN's fake geocode result points
ROOF_FAR_AWAY = "Gartenweg"  # the address lands ~11 m from the nearest roof


def _fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


def _unavailable() -> httpx.Response:
    return httpx.Response(503, json={"error": {"message": "Service unavailable"}})


def fake_google(request: httpx.Request) -> httpx.Response:
    host, params = request.url.host, request.url.params
    address = params.get("address", "")
    if host == "maps.googleapis.com":
        if GOOGLE_DOWN in address:
            return _unavailable()
        if OUTSIDE_GERMANY in address:
            return httpx.Response(200, json=_fixture("geocode_at.json"))
        if ROOF_FAR_AWAY in address:
            geocode = _fixture("geocode_de.json")
            geocode["results"][0]["geometry"]["location"]["lat"] = 52.10025
            return httpx.Response(200, json=geocode)
        if SOLAR_DOWN in address:
            geocode = _fixture("geocode_de.json")
            location = geocode["results"][0]["geometry"]["location"]
            location["lat"] = float(SOLAR_DOWN_LATITUDE)
            return httpx.Response(200, json=geocode)
    solar_down = params.get("location.latitude") == SOLAR_DOWN_LATITUDE
    if host == "solar.googleapis.com" and solar_down:
        return _unavailable()
    fixture = RESPONSES.get(host)
    if fixture is None:
        return httpx.Response(404, json={"error": {"message": "not faked"}})
    return httpx.Response(200, json=_fixture(fixture))


class FakeGoogleClient(httpx.Client):
    def __init__(self, *args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(fake_google)
        super().__init__(*args, **kwargs)


httpx.Client = FakeGoogleClient  # type: ignore[misc]

# The fixture checks the app's log for this line, so a fake that silently didn't
# load (and real Google being called) fails the tests straight away.
print("fake Google APIs active", flush=True)
