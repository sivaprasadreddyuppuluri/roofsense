"""HTTP helpers shared by the Google API clients."""

import httpx
from pydantic import BaseModel, ValidationError

from roofsense.google import GoogleApiError, UnexpectedResponseError


def get(client: httpx.Client, url: str, params: dict, service: str) -> httpx.Response:
    """GET with query params (HTTPX URL-encodes them, e.g. umlauts)."""
    return send(client, "GET", url, params, service)


def send(
    client: httpx.Client,
    method: str,
    url: str,
    params: dict,
    service: str,
    json: dict | None = None,
) -> httpx.Response:
    """Send a request, turning network failures into GoogleApiError."""
    try:
        return client.request(method, url, params=params, json=json)
    except httpx.HTTPError as exc:
        # Deliberately not including str(exc): it can contain the URL, and with it the API key.
        raise GoogleApiError(
            f"{service} could not be reached ({type(exc).__name__})."
        ) from exc


def raise_for_status(response: httpx.Response, service: str) -> None:
    """Raise GoogleApiError for non-200 responses, including Google's error message if any."""
    if response.status_code == 200:
        return
    detail = None
    try:
        detail = response.json().get("error", {}).get("message")
    except (ValueError, AttributeError):
        pass  # body is not the usual Google JSON error
    suffix = f": {detail}" if detail else "."
    raise GoogleApiError(f"{service} returned HTTP {response.status_code}{suffix}")


def parse[M: BaseModel](response: httpx.Response, model: type[M], service: str) -> M:
    """Validate a JSON response body against a Pydantic model."""
    try:
        return model.model_validate_json(response.content)
    except ValidationError as exc:
        raise UnexpectedResponseError(
            f"{service} returned an unexpected response."
        ) from exc
