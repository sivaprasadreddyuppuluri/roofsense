"""Streamlit wrapper for the address field with keyboard-friendly suggestions.

The JavaScript lives in address_input.js. Python fetches the suggestions (with
the server key) and passes them in; the browser reports what the homeowner
typed or picked.
"""

from pathlib import Path
from typing import Any

import streamlit as st
from pydantic import BaseModel, ValidationError
from streamlit.components.v2 import component

from roofsense.models import AddressSuggestion

_ADDRESS_INPUT = component(
    "roofsense_address_input",
    js=Path(__file__).with_name("address_input.js").read_text(encoding="utf-8"),
)


class AddressEvents(BaseModel):
    query: str = ""  # the text in the field
    chosen: AddressSuggestion | None = None  # the suggestion picked last, if any


def current_query(key: str) -> str:
    """What the homeowner has typed so far (kept by the component across reruns)."""
    return (st.session_state.get(key) or {}).get("query") or ""


def address_input(
    *,
    label: str,
    label_visible: bool = True,
    placeholder: str,
    suggestions: list[AddressSuggestion],
    for_query: str,
    key: str,
) -> AddressEvents:
    result = _ADDRESS_INPUT(
        key=key,
        data={
            "label": label,
            "label_visible": label_visible,
            "placeholder": placeholder,
            "query": current_query(key),
            "suggestions": [s.model_dump() for s in suggestions],
            "for_query": for_query.strip(),
        },
        default={"query": ""},
        on_query_change=lambda: None,
        on_chosen_change=lambda: None,
    )
    query = result.query
    return AddressEvents(
        query=query if isinstance(query, str) else "",
        chosen=parse_chosen(result.chosen),
    )


def parse_chosen(value: Any) -> AddressSuggestion | None:
    """A suggestion picked in the browser, or None if there was none (or it's invalid)."""
    try:
        return AddressSuggestion.model_validate(value)
    except ValidationError:
        return None
