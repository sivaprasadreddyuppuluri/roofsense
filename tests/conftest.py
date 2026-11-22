import json
from collections.abc import Callable
from pathlib import Path

import httpx
import pytest

FIXTURES = Path(__file__).parent / "fixtures"

# Fake key: lets tests assert that the key never leaks into error messages.
API_KEY = "test-api-key-123"


@pytest.fixture
def load_json() -> Callable[[str], dict]:
    """Load a fictional API response from tests/fixtures/."""

    def _load(name: str) -> dict:
        return json.loads((FIXTURES / name).read_text())

    return _load


def mock_client(handler: Callable[[httpx.Request], httpx.Response]) -> httpx.Client:
    """An HTTPX client whose requests go to `handler` instead of the network."""
    return httpx.Client(transport=httpx.MockTransport(handler))
