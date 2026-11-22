import pytest

from roofsense.address_input import parse_chosen
from roofsense.models import AddressSuggestion


def test_chosen_suggestion_from_the_browser():
    value = {"place_id": "FICTIONAL_PLACE_1", "text": "Musterstraße 1, Musterstadt"}

    assert parse_chosen(value) == AddressSuggestion(
        place_id="FICTIONAL_PLACE_1", text="Musterstraße 1, Musterstadt"
    )


@pytest.mark.parametrize(
    "value", [None, {}, {"text": "no id"}, {"place_id": 5, "text": "x"}, "oops"]
)
def test_missing_or_invalid_choice_is_ignored(value):
    assert parse_chosen(value) is None
