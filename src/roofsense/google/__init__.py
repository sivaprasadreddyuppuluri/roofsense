"""Clients for Google Maps Platform APIs."""


class GoogleApiError(Exception):
    """A Google API could not be reached or returned an error.

    Messages must never contain the request URL, because it includes the API key.
    """


class UnexpectedResponseError(GoogleApiError):
    """A Google API answered, but not in the format we expect."""
