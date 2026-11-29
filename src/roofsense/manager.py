"""The account manager's view of saved enquiries: access check and formatting.

No Streamlit code here, so every label and number can be unit tested.
"""

import hmac
from datetime import datetime
from enum import StrEnum
from urllib.parse import quote, urlencode
from zoneinfo import ZoneInfo

from roofsense.energy import EnergyProfile
from roofsense.roofs import face_label, orientation_label
from roofsense.storage import (
    EnquiryStatus,
    SavedRoof,
    SavedSubmission,
    SubmissionOverview,
)

LOCAL_TIME = ZoneInfo("Europe/Berlin")
NOT_GIVEN = "not given"
DIRECTION_GROUPS = {
    "South": {"S", "SE", "SW"},
    "East / West": {"E", "W"},
    "North": {"N", "NE", "NW"},
    "Flat": {"flat"},
    "Unknown": {"unknown"},
}
CLOSED_STATUSES = {EnquiryStatus.WON, EnquiryStatus.LOST}


class QueueView(StrEnum):
    """Filters for the account manager's list."""

    OPEN = "Open"
    WON = "Won"
    LOST = "Lost"
    ALL = "All"


# --- Work queue --------------------------------------------------------------------


def _in_view(enquiry: SubmissionOverview, view: QueueView) -> bool:
    if view == QueueView.OPEN:
        return enquiry.status not in CLOSED_STATUSES
    if view == QueueView.ALL:
        return True
    return enquiry.status == view.value


def filter_enquiries(
    enquiries: list[SubmissionOverview], view: QueueView, search: str
) -> list[SubmissionOverview]:
    """Enquiries in this view whose name, email or address contains the search text."""
    needle = search.strip().lower()
    return [
        e
        for e in enquiries
        if _in_view(e, view) and needle in f"{e.name} {e.email} {e.address}".lower()
    ]


def queue_counts(enquiries: list[SubmissionOverview]) -> dict[QueueView, int]:
    return {view: len(filter_enquiries(enquiries, view, "")) for view in QueueView}


def password_matches(given: str, *, expected: str | None) -> bool:
    """Constant-time comparison, so timing doesn't reveal how much was right."""
    if not expected:
        return False  # no password configured: the area stays locked
    return hmac.compare_digest(given.encode(), expected.encode())


def received_label(created_at: datetime) -> str:
    """When the enquiry arrived, in German time, e.g. "4 May 2026, 11:30"."""
    local = created_at.astimezone(LOCAL_TIME)
    return f"{local.day} {local:%b %Y, %H:%M}"


def received_day(created_at: datetime) -> str:
    """The day only, for the list, e.g. "4 May"."""
    local = created_at.astimezone(LOCAL_TIME)
    return f"{local.day} {local:%b}"


def roof_area_m2(roof: SavedRoof) -> float:
    return sum(f.area_m2 for f in roof.faces)


def roof_title(roof: SavedRoof) -> str:
    parts = [f"Roof {roof.number}"]
    if roof.google_building_id:
        imagery = f"imagery {roof.imagery_quality}"
        if roof.imagery_date:
            imagery += f", {roof.imagery_date:%b %Y}"
        parts += ["from Google", imagery]
    elif roof.outline:
        parts.append("drawn by the homeowner")
    else:
        parts.append("entered by the homeowner")  # without the map
    parts.append(f"{roof_area_m2(roof):.0f} m²")
    return " · ".join(parts)


def face_rows(roof: SavedRoof) -> list[dict[str, str]]:
    """One table row per face; Google's values only where the homeowner changed them."""
    rows = []
    for face in roof.faces:
        source = face.source
        if face.source == "edited":
            original = face.model_copy(
                update={
                    "pitch_degrees": face.google_pitch_degrees,
                    "azimuth_degrees": face.google_azimuth_degrees,
                }
            )
            source = (
                f"edited (Google: {face_label(original)}, {face.google_area_m2:.0f} m²)"
            )
        elif face.source == "drawn by you":
            source = "drawn by homeowner"
        elif face.source == "added by you":
            source = "added by homeowner"
        rows.append(
            {
                "Direction": face_label(face),
                "Area": f"{face.area_m2:.0f} m²",
                "Source": source,
            }
        )
    return rows


def area_by_direction(roofs: list[SavedRoof]) -> list[tuple[str, float]]:
    """Roof area per compass group, e.g. [("South", 820), ("Flat", 120)]. Measured, not estimated."""
    totals = dict.fromkeys(DIRECTION_GROUPS, 0.0)
    for face in (f for r in roofs for f in r.faces):
        label = orientation_label(face)
        group = next(g for g, labels in DIRECTION_GROUPS.items() if label in labels)
        totals[group] += face.area_m2
    return [(group, area) for group, area in totals.items() if area > 0]


def quality_notes(enquiry: SavedSubmission) -> list[str]:
    """Things the account manager should double-check before quoting."""
    notes = []
    if enquiry.location_type != "ROOFTOP":
        notes.append("Address located only approximately - check the roofs")
    for roof in enquiry.roofs:
        if roof.google_building_id and roof.imagery_quality != "HIGH":
            notes.append(
                f"Roof {roof.number}: Google imagery quality {roof.imagery_quality}"
            )
    by_homeowner = [r for r in enquiry.roofs if not r.google_building_id]
    drawn = sum(bool(r.outline) for r in by_homeowner)
    entered = len(by_homeowner) - drawn
    if drawn:
        notes.append(f"{drawn} {_plural(drawn, 'roof')} drawn by the homeowner")
    if entered:
        notes.append(
            f"{entered} {_plural(entered, 'roof')} entered by the homeowner "
            "without the map"
        )
    changed = sum(
        f.source in ("edited", "added by you")
        for r in enquiry.roofs
        if r.google_building_id
        for f in r.faces
    )
    if changed:
        notes.append(f"{changed} {_plural(changed, 'value')} changed by the homeowner")
    return notes


def _plural(count: int, word: str) -> str:
    return word if count == 1 else word + "s"


def energy_rows(energy: EnergyProfile) -> list[tuple[str, str]]:
    heating = ", ".join(h.value for h in energy.heating)
    car = energy.electric_car.value
    if energy.car_km_per_year:
        car += f" · {energy.car_km_per_year:,} km/year"
    return [
        ("People in household", str(energy.household_size)),
        ("Heating", heating),
        (
            "Heat pump planned",
            energy.heat_pump_plan.value if energy.heat_pump_plan else "already has one",
        ),
        ("Electric car", car),
        ("Home battery interest", energy.battery_interest.value),
        (
            "Annual electricity use",
            f"{energy.annual_kwh:,.0f} kWh" if energy.annual_kwh else NOT_GIVEN,
        ),
        (
            "Electricity price",
            f"{energy.price_ct_per_kwh:g} ct/kWh"
            if energy.price_ct_per_kwh
            else NOT_GIVEN,
        ),
    ]


def google_maps_url(latitude: float, longitude: float) -> str:
    query = urlencode({"api": 1, "query": f"{latitude},{longitude}"})
    return f"https://www.google.com/maps/search/?{query}"


def place_label(address: str) -> str:
    """Postcode and town from a Google address, e.g. "12345 Musterstadt"."""
    parts = address.removesuffix(", Germany").split(", ")
    return parts[-1]


NOTES_PREVIEW_LINES = 2
NOTES_PREVIEW_LINE_CHARS = 160  # a long line wraps onto several screen lines


def notes_preview(notes: str) -> tuple[list[str], bool]:
    """The first lines of the account manager's notes, and whether there is more."""
    lines = [line.strip() for line in notes.splitlines() if line.strip()]
    shown = lines[:NOTES_PREVIEW_LINES]
    shortened = any(len(line) > NOTES_PREVIEW_LINE_CHARS for line in shown)
    preview = [
        line[:NOTES_PREVIEW_LINE_CHARS] + "…"
        if len(line) > NOTES_PREVIEW_LINE_CHARS
        else line
        for line in shown
    ]
    return preview, shortened or len(lines) > NOTES_PREVIEW_LINES


def delete_question(enquiry: SavedSubmission) -> str:
    """The confirmation question before deleting: names whose enquiry it is (AC15)."""
    return (
        f"Delete the enquiry from {enquiry.name} ({enquiry.address})? "
        "Its roofs, energy use and notes are deleted too. This can't be undone."
    )


# --- Homeowner input shown to the account manager ------------------------------------

# Characters Streamlit's markdown gives a meaning ($ for maths, | for tables, ...).
_MARKDOWN_SPECIAL = set("\\`*_{}[]()#+-.!|<>~$")


def escape_markdown(text: str) -> str:
    """Homeowner text (name, address) shown as plain text in markdown: a name like
    "[Click here](https://...)" mustn't become a link in front of the account manager."""
    return "".join(f"\\{c}" if c in _MARKDOWN_SPECIAL else c for c in text)


def mailto_url(email: str) -> str:
    """A mailto: link to exactly this address. Our email check allows "?" and "&",
    which would otherwise add recipients or text (mailto:a@b.de?cc=...)."""
    return "mailto:" + quote(email, safe="@")
