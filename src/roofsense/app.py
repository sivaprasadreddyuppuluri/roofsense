"""RoofSense Streamlit UI. Display only: business logic lives in roofsense.onboarding,
roofsense.roofs, roofsense.outline and roofsense.map_data.

Run with: uv run streamlit run src/roofsense/app.py
"""

import logging
from datetime import UTC, datetime
from uuid import uuid4

import httpx
import streamlit as st
from dotenv import load_dotenv

from roofsense.address_input import address_input, current_query
from roofsense.config import ConfigError, load_settings
from roofsense.contact import CONSENT_TEXT, ContactValidationError, make_contact
from roofsense.energy import (
    BatteryInterest,
    ElectricCar,
    EnergyValidationError,
    Heating,
    HeatPumpPlan,
    make_energy_profile,
)
from roofsense.google import GoogleApiError
from roofsense.google.geocoding import AddressNotFoundError
from roofsense.google.solar import NoSolarDataError
from roofsense.manager_page import show_enquiries, show_login
from roofsense.map_data import CANDIDATE, map_layers, roof_colour
from roofsense.models import (
    AddressSuggestion,
    BuildingInsights,
    FaceSource,
    GeocodedAddress,
    LatLng,
    SelectedRoof,
)
from roofsense.onboarding import (
    MIN_SUGGESTION_CHARS,
    EmptyAddressError,
    RoofLookup,
    UnsupportedCountryError,
    far_roof_note,
    locate_address,
    locate_place,
    look_up_roof_at,
    suggest_addresses,
)
from roofsense.outline import (
    PitchSource,
    RoofType,
    add_drawn_roof,
    add_roof_by_hand,
    drawn_faces,
    drawn_roofs_covering,
    outline_area_m2,
    pitch_prefill,
    roofs_under_outline,
    slope_options,
)
from roofsense.roof_map import roof_map
from roofsense.roofs import (
    DIRECTIONS,
    FaceValidationError,
    add_face,
    add_roof,
    azimuth_for_direction,
    can_continue,
    compass_direction,
    continue_hint,
    delete_face,
    edit_face,
    face_action_label,
    face_label,
    included_faces,
    orientation_label,
    remove_roof,
    remove_roofs_at,
    roofs_to_submit,
    suggested_roof,
    toggle_face,
    total_area_m2,
)
from roofsense.storage import (
    DuplicateEmailError,
    StorageError,
    Submission,
    connect,
    save_submission,
)

MAP_ZOOM = 20
MAP_HEIGHT_PX = 560
HTTP_TIMEOUT_S = 15
ADDRESS_INPUT_KEY = "address_input"
STEPS = ["Address", "Your roofs", "Energy use", "Contact"]
STEP_ROOFS, STEP_ENERGY, STEP_CONTACT = "roofs", "energy", "contact"
STEP_DONE = "done"
ENQUIRY_RESPONSE_BUSINESS_DAYS = 3
# Face table: direction, pitch, area, source, include/delete, edit.
FACE_COLUMNS = [2.2, 1, 1.4, 1.6, 0.9, 0.6]
EXCLUDED_STYLE = ("#ffffff", "#4b5563")
SOURCE_STYLES = {
    FaceSource.GOOGLE: ("#f3f4f6", "#4b5563"),
    FaceSource.EDITED: ("#fef3c7", "#92400e"),
    FaceSource.MANUAL: ("#dbeafe", "#1e40af"),
    FaceSource.DRAWN: ("#ede9fe", "#5b21b6"),
}

st.set_page_config(
    page_title="RoofSense", page_icon=":material/roofing:", layout="wide"
)

# Layout polish the theme can't express: a soft "sunrise" page background, and
# table-like face rows with row separators.
st.markdown(
    """<style>
    .stApp {
      background:
        radial-gradient(900px 420px at 0% -5%, rgba(251, 191, 36, .24), transparent 65%),
        radial-gradient(900px 420px at 100% -5%, rgba(56, 189, 248, .20), transparent 65%),
        linear-gradient(180deg, #fbfcfe 0%, #f1f4f8 100%);
      background-attachment: fixed;
    }
    [data-testid="stHeader"] { background: transparent; }
    /* Streamlit leaves ~6rem above the content; the roof step needs that room. */
    [data-testid="stMainBlockContainer"] { padding-top: 2rem; }
    /* Energy numbers are typed: no clear (x) or +/- buttons. */
    :is(.st-key-energy_household, .st-key-energy_car_km, .st-key-energy_kwh,
        .st-key-energy_price) :is([data-testid="stNumberInputClearButton"],
        [data-testid="stNumberInputStepDown"], [data-testid="stNumberInputStepUp"]) {
      display: none; }
    /* No "Press Enter to apply" anywhere: a value is also taken on leaving the field. */
    [data-testid="InputInstructions"] { display: none; }
    /* Streamlit's "Link to heading" anchors: an extra, vaguely named Tab stop on
       every heading, with no use here. display:none removes them from Tab order. */
    [data-testid="stHeaderActionElements"] { display: none; }
    /* Icon-only face buttons: the text label is for screen readers only. */
    [class*="st-key-faceedit_"] button, [class*="st-key-facedelete_"] button,
    [class*="st-key-roofremove_"] button {
      position: relative;
    }
    [class*="st-key-faceedit_"] button [data-testid="stMarkdownContainer"],
    [class*="st-key-facedelete_"] button [data-testid="stMarkdownContainer"],
    [class*="st-key-roofremove_"] button [data-testid="stMarkdownContainer"] {
      position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px;
      overflow: hidden; clip: rect(0, 0, 0, 0); white-space: nowrap; border: 0;
    }
    /* Secondary text: #5b6472 keeps 4.5:1 contrast (WCAG AA) even on the
       darkest part of the background. Checked by tests/e2e/test_accessibility.py. */
    .muted { color: #5b6472; }
    /* Streamlit fades captions with opacity: .6, which would undo the colour. */
    [data-testid="stCaptionContainer"] { color: #5b6472; opacity: 1; }
    .num { text-align: right; font-variant-numeric: tabular-nums;
           padding-right: .75rem; }
    /* Face tables: one font size, one row height, everything on one line. */
    [class*="st-key-facehead"], [class*="st-key-facerow"] { font-size: .9rem; }
    [class*="st-key-facehead"] *, [class*="st-key-facerow"] * { font-size: .9rem; }
    .colhead { color: #5b6472; font-weight: 500; white-space: nowrap; }
    .badge { padding: 2px 8px; border-radius: 999px; font-weight: 500;
             white-space: nowrap; }
    /* Lines go on the row itself (it always fits its content), not on Streamlit's
       container around it, which can be shorter than the text inside. */
    [class*="st-key-facehead"] [data-testid="stHorizontalBlock"] {
      border-bottom: 1px solid #e5e7eb; padding: .5rem 0 .4rem; }
    [class*="st-key-facerow"] [data-testid="stHorizontalBlock"] {
      border-bottom: 1px solid #f0f1f3; min-height: 2.6rem; }
    /* Streamlit pulls markdown up with margin-bottom: -1rem; in a table row that
       put the line through the text and shifted cells against the buttons. */
    [class*="st-key-facehead"] [data-testid="stMarkdownContainer"],
    [class*="st-key-facerow"] [data-testid="stMarkdownContainer"] {
      margin-bottom: 0 !important; }
    [class*="st-key-facehead"] p, [class*="st-key-facerow"] p { margin: 0;
                                                                line-height: 1.4; }
    [class*="st-key-facerow"] [data-testid="stHorizontalBlock"],
    [class*="st-key-facehead"] [data-testid="stHorizontalBlock"] { gap: .5rem;
                                                                   align-items: center; }
    /* Widgets in a row: no extra space above or below, so they line up with text. */
    [class*="st-key-facerow"] [data-testid="stElementContainer"] { margin: 0; }
    [class*="st-key-facerow"] [data-testid="stCheckbox"],
    [class*="st-key-facerow"] label { margin: 0; min-height: 0; }
    [class*="st-key-facerow"] button { min-height: 0; padding-top: 0;
                                       padding-bottom: 0; }
    </style>""",
    unsafe_allow_html=True,
)

# Technical details of failures go here (stderr), never to the homeowner's screen.
log = logging.getLogger("roofsense")
if not log.handlers:  # Streamlit reruns this script: configure once
    _handler = logging.StreamHandler()
    _handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    )
    log.addHandler(_handler)
    log.setLevel(logging.INFO)

load_dotenv()
try:
    settings = load_settings()
except ConfigError as exc:
    st.error(str(exc))
    st.stop()


@st.cache_data(ttl="10m", max_entries=500, show_spinner=False)
def address_suggestions(text: str, _session_token: str) -> list[AddressSuggestion]:
    """Cached per text, so reruns (e.g. clicking a suggestion) don't call Google again.

    The leading underscore keeps the session token out of the cache key.
    """
    with httpx.Client(timeout=HTTP_TIMEOUT_S) as client:
        return suggest_addresses(
            client, text, settings.google_maps_api_key, _session_token
        )


@st.cache_resource
def database(url: str):
    """One connection pool for all sessions; tables are created on first use."""
    return connect(url)


state = st.session_state
state.setdefault("address", None)  # GeocodedAddress
# Groups one homeowner's typing into one Google search session (billing).
state.setdefault("address_session", str(uuid4()))
state.setdefault("candidate", None)  # RoofLookup at the last searched point
state.setdefault("candidate_excluded", set())  # its faces switched off on the map
state.setdefault("switch_versions", {})  # "roof#face" -> version of its switch
state.setdefault("roofs", [])  # list[SelectedRoof] the homeowner added
state.setdefault("energy_checked", False)  # "Continue" pressed on the energy step
state.setdefault("notice", None)  # confirmation shown once under "Your roofs"
state.setdefault("lookup_message", None)  # (level, text) when no candidate was found
state.setdefault("step", STEP_ROOFS)  # after the address: roofs, energy or contact
state.setdefault("energy_draft", {})  # energy answers so far, kept when going back
state.setdefault("energy", None)  # EnergyProfile once the energy step is complete
state.setdefault("contact_draft", {})  # email and consent so far
state.setdefault("submitted_email", None)  # set once the enquiry is saved
state.setdefault("view", "homeowner")  # or "manager": the account manager area
state.setdefault("manager_unlocked", False)  # password entered in this session


# --- State changes ---------------------------------------------------------------


def find_candidate_at(
    point: LatLng, not_found_message: str, *, from_address: bool = False
) -> None:
    state.candidate, state.lookup_message = None, None
    state.candidate_excluded = set()  # faces switched off on the suggested roof
    forget_face_switches([CANDIDATE])
    try:
        with httpx.Client(timeout=HTTP_TIMEOUT_S) as client:
            state.candidate = look_up_roof_at(
                client, point, settings.google_maps_api_key, from_address=from_address
            )
    except NoSolarDataError:
        state.lookup_message = ("info", not_found_message)
    except GoogleApiError as exc:
        log.warning("Roof lookup failed: %s", exc)  # technical detail: log only
        state.lookup_message = (
            "error",
            (
                "We couldn't look up the roof right now. Please try again later, "
                "or add your roof yourself."
            ),
        )


def replace_roof(updated: SelectedRoof) -> None:
    state.roofs = [updated if r.id == updated.id else r for r in state.roofs]


def roof_by_id(roof_id: str) -> SelectedRoof:
    return next(r for r in state.roofs if r.id == roof_id)


def on_add(building: BuildingInsights) -> None:
    state.roofs = add_roof(state.roofs, building, excluded=state.candidate_excluded)
    state.notice = "Roof added"


def on_replace(building: BuildingInsights, covered: list[int]) -> None:
    (suggested,) = add_roof([], building, excluded=state.candidate_excluded)
    if not included_faces(suggested):
        return  # nothing to replace the drawing with: keep it
    forget_face_switches([state.roofs[i].id for i in covered])
    state.roofs = add_roof(
        remove_roofs_at(state.roofs, covered),
        building,
        excluded=state.candidate_excluded,
    )
    state.notice = "Roof replaced"


def face_switch_key(roof_id: str, index: int) -> str:
    """The widget key of a face's Include switch.

    The switch is created with value=..., never by writing its state first: a
    state written before the switch exists can be overwritten by the browser's
    default during a rerun, which would switch the face off by itself. After a
    map click the version goes up, so the switch is recreated with the new value.
    """
    version = state.switch_versions.get(f"{roof_id}#{index}", 0)
    return f"faceinclude_{roof_id}_{index}_v{version}"


def bump_switch(roof_id: str, index: int) -> None:
    key = f"{roof_id}#{index}"
    state.switch_versions[key] = state.switch_versions.get(key, 0) + 1


def on_toggle_face(roof_id: str, index: int) -> None:
    """A click on one of Google's faces on the map: include or exclude it.

    Ignores a click the page has moved on from (a removed roof, a changed list).
    """
    if roof_id == CANDIDATE:
        if state.candidate and index < len(state.candidate.building.segments):
            state.candidate_excluded ^= {index}  # not added yet: just remember it
            bump_switch(CANDIDATE, index)  # its switch shows the new state
        return
    roof = next((r for r in state.roofs if r.id == roof_id), None)
    if roof is None or index >= len(roof.faces) or roof.faces[index].original is None:
        return
    roof = toggle_face(roof, index)
    replace_roof(roof)
    bump_switch(roof_id, index)  # its switch in the roof list shows the new state
    state.notice = "Face excluded" if roof.faces[index].excluded else "Face included"


def on_candidate_switch(index: int, key: str) -> None:
    """A switch in the suggested roof's table: set it to what the switch shows."""
    included = state[key]
    if (index in state.candidate_excluded) == included:  # differs: switch it
        state.candidate_excluded ^= {index}


def on_face_switch(roof_id: str, index: int, key: str) -> None:
    """The face's switch in the roof list: set it to what the switch shows."""
    roof = roof_by_id(roof_id)
    included = state[key]
    if roof.faces[index].excluded == included:  # differs: switch it
        roof = toggle_face(roof, index)
        replace_roof(roof)
    state.notice = "Face included" if included else "Face excluded"


def roof_names(indices: list[int], *, detailed: bool = False) -> str:
    """E.g. "Roof 4", "Roofs 3 and 4", or "Roof 4 (from Google)" when detailed."""

    def name(i: int) -> str:
        if not detailed:
            return str(i + 1)
        origin = "from Google" if state.roofs[i].building else "drawn by you"
        return f"{i + 1} ({origin})"

    names = [name(i) for i in indices]
    joined = (
        names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
    )
    return f"{'Roof' if len(names) == 1 else 'Roofs'} {joined}"


# Energy question -> its widget key (session state holds a changed value before the
# page redraws, so problems can be checked before the widgets are drawn again).
ENERGY_WIDGETS = {
    "household_size": "energy_household",
    "heating": "energy_heating",
    "heat_pump_plan": "energy_heat_pump",
    "electric_car": "energy_car",
    "car_km_per_year": "energy_car_km",
    "battery_interest": "energy_battery",
    "annual_kwh": "energy_kwh",
    "price_ct_per_kwh": "energy_price",
}


def energy_answers(draft: dict) -> dict:
    return {field: draft.get(field) for field in ENERGY_WIDGETS}


def live_energy_answers(draft: dict) -> dict:
    """The answers as they are now, including a change not yet in the draft."""
    return {
        field: st.session_state.get(key, draft.get(field))
        for field, key in ENERGY_WIDGETS.items()
    }


def energy_problems(answers: dict) -> dict[str, str]:
    """Each unanswered or implausible question and its message, by field."""
    try:
        make_energy_profile(**answers)
    except EnergyValidationError as exc:
        return exc.by_field
    return {}


def field_error(errors: dict[str, str], field: str) -> None:
    """The problem with one question, shown right under it."""
    if field in errors:
        st.error(errors[field], icon=":material/error:")


def on_add_by_hand() -> None:
    state.roofs = add_roof_by_hand(state.roofs)


def forget_face_switches(roof_ids: list[str] | None = None) -> None:
    """New switches for these roofs' faces (or all), so a roof added again starts
    with its switches matching its faces."""
    for key in list(state.switch_versions):
        if roof_ids is None or key.split("#")[0] in roof_ids:
            state.switch_versions[key] += 1


def on_remove(building_id: str) -> None:
    state.roofs = remove_roof(state.roofs, building_id)
    forget_face_switches([building_id])
    if state.candidate and state.candidate.building.id == building_id:
        state.candidate_excluded = set()  # a fresh start for the suggestion


def on_delete_face(roof_id: str, index: int) -> None:
    replace_roof(delete_face(roof_by_id(roof_id), index))
    state.notice = "Roof face deleted"


def go_to(step: str) -> None:
    state.step = step


@st.dialog("Change address?")
def confirm_change_address() -> None:
    st.markdown(
        "Your roofs will be removed, including any changes you made to them. "
        "This can't be undone."
    )
    change_col, cancel_col = st.columns(2)
    if change_col.button("Change address", type="primary", width="stretch"):
        on_change_address()
        st.rerun()
    if cancel_col.button("Cancel", width="stretch"):
        st.rerun()


def on_change_address() -> None:
    state.address, state.candidate, state.lookup_message = None, None, None
    state.candidate_excluded = set()
    state.roofs = []
    forget_face_switches()
    state.step, state.energy_draft, state.energy = STEP_ROOFS, {}, None
    state.energy_checked = False


@st.dialog("Roof face")
def face_dialog(roof_id: str, index: int | None) -> None:
    """Edit an existing face (index) or add a new one (index None)."""
    roof = roof_by_id(roof_id)
    face = roof.faces[index] if index is not None else None

    # A direction to pick, not degrees to type; the exact degrees stay visible.
    current = face.azimuth_degrees if face else None
    direction = st.segmented_control(
        "Faces towards",
        DIRECTIONS,
        default=compass_direction(current) if current is not None else None,
        help="The direction the face slopes down towards. Leave it empty for a "
        "flat roof.",
    )
    azimuth = azimuth_for_direction(direction, current=current) if direction else None
    if azimuth is not None:
        st.caption(f"{azimuth:.0f}° (0 = north, 90 = east, 180 = south, 270 = west)")
    pitch = st.number_input(
        "Pitch (°)",
        min_value=0.0,
        max_value=90.0,
        step=1.0,
        value=face.pitch_degrees if face else None,
        placeholder="e.g. 35",
        format="%.0f",
        help="Roof slope: 0 = flat, 45 = steep",
    )
    area = st.number_input(
        "Area (m²)",
        min_value=0.0,
        step=0.5,
        value=face.area_m2 if face else None,
        placeholder="e.g. 40",
        format="%.1f",
        help="Surface of this roof face (measured along the slope)",
    )
    if face and face.original:
        o = face.original
        google_direction = (
            f"{o.azimuth_degrees:.0f}°"
            if o.azimuth_degrees is not None
            else "direction unknown"  # not 0°, which would read as north
        )
        st.caption(
            f"Google's values: {google_direction}, "
            f"pitch {o.pitch_degrees or 0:.0f}°, {o.area_m2:.1f} m²"
        )

    save_col, cancel_col = st.columns(2)
    if save_col.button("Save", type="primary", width="stretch"):
        try:
            updated = (
                edit_face(roof, index, pitch=pitch, azimuth=azimuth, area=area)
                if index is not None
                else add_face(roof, pitch=pitch, azimuth=azimuth, area=area)
            )
        except FaceValidationError as exc:
            st.error(str(exc))
            return
        replace_roof(updated)
        st.rerun()
    if cancel_col.button("Cancel", width="stretch"):
        st.rerun()


@st.dialog("Draw a missing roof")
def drawn_roof_dialog(outline: list[LatLng]) -> None:
    """Turn a drawn outline into roof faces: roof type, slope direction, pitch."""
    st.markdown(
        f"Footprint: **{outline_area_m2(outline):.1f} m²** "
        "<span class='muted'>(seen from above)</span>",
        unsafe_allow_html=True,
    )
    roof_type = st.radio(
        "Roof type", list(RoofType), index=2, horizontal=True, key="drawn_type"
    )
    st.caption(
        "More complex roof (L-shape, half-hip, dormers)? Cancel, then draw each "
        "roof face separately and choose **One slope**."
    )

    azimuths: tuple[float, ...] = ()
    if roof_type == RoofType.HIP:
        (s1, s2), (e1, e2) = slope_options(outline)
        st.caption(
            f"Long sides slope towards {compass_direction(s1)} & "
            f"{compass_direction(s2)}, short ends towards {compass_direction(e1)} & "
            f"{compass_direction(e2)}."
        )
    elif roof_type != RoofType.FLAT:
        pairs = slope_options(outline)
        if roof_type == RoofType.GABLE:
            hints = ["ridge along the long side", "ridge across the short side"]
            choices = {
                f"{compass_direction(a)} & {compass_direction(b)} "
                f"({a:.0f}° / {b:.0f}°) - {hint}": (a, b)
                for (a, b), hint in zip(pairs, hints, strict=True)
            }
            label = "The two sides slope down towards"
        else:
            choices = {
                f"{compass_direction(a)} ({a:.0f}°)": (a,)
                for pair in pairs
                for a in pair
            }
            label = "The roof slopes down towards"
        azimuths = choices[st.radio(label, list(choices), key=f"drawn_dir_{roof_type}")]

    sloped = roof_type != RoofType.FLAT
    prefill = pitch_prefill(
        outline, state.roofs, state.candidate.building if state.candidate else None
    )
    pitch = st.number_input(
        "Pitch (°)",
        min_value=0.0,
        max_value=89.0,
        step=1.0,
        value=float(prefill.degrees) if sloped else 0.0,
        placeholder="e.g. 35",
        format="%.0f",
        help="Roof slope: 0 = flat, 45 = steep",
        key=f"drawn_pitch_{roof_type}",
    )
    if sloped:
        source = (
            f"Roof {prefill.roof_index + 1} next to it"
            if prefill.source == PitchSource.NEARBY_ROOF
            and prefill.roof_index is not None
            else prefill.source.value
        )
        st.caption(
            f"Pre-filled from {source} ({prefill.degrees:.0f}°). "
            "Change it if this roof is steeper or flatter."
        )

    faces = None
    if pitch is None:
        st.caption("Enter the pitch to see the roof's area.")
    else:
        try:
            faces = drawn_faces(outline, roof_type, pitch=pitch, azimuths=azimuths)
        except FaceValidationError as exc:
            st.error(str(exc))
    if faces:
        listed = ", ".join(f"{face_label(f)} {f.area_m2:.1f} m²" for f in faces)
        st.caption(
            f"Creates {len(faces)} {'face' if len(faces) == 1 else 'faces'}: "
            f"{listed} (measured along the slope)."
        )

    overlaps = roofs_under_outline(state.roofs, outline)
    if not overlaps:
        save_col, cancel_col = st.columns(2)
        if (
            save_col.button(
                "Add roof", type="primary", width="stretch", disabled=not faces
            )
            and faces
        ):
            state.roofs = add_drawn_roof(state.roofs, outline, faces)
            st.rerun()
    else:
        st.warning(
            f"This outline covers {roof_names(overlaps, detailed=True)}, so its area "
            "would be counted twice. Replace it, or add this anyway if it really is "
            "a separate roof.",
            icon=":material/warning:",
        )
        replace_col, add_col, cancel_col = st.columns(3)
        if (
            replace_col.button(
                f"Replace {roof_names(overlaps)}",
                type="primary",
                width="stretch",
                disabled=not faces,
            )
            and faces
        ):
            forget_face_switches([state.roofs[i].id for i in overlaps])
            state.roofs = add_drawn_roof(
                remove_roofs_at(state.roofs, overlaps), outline, faces
            )
            state.notice = "Roof replaced"
            st.rerun()
        if add_col.button("Add anyway", width="stretch", disabled=not faces) and faces:
            state.roofs = add_drawn_roof(state.roofs, outline, faces)
            state.notice = "Drawn roof added"
            st.rerun()
    if cancel_col.button("Cancel", width="stretch"):
        st.rerun()


# --- Display helpers -------------------------------------------------------------


def progress(current: int) -> None:
    """Step indicator: where the homeowner is and what comes next."""
    parts = []
    for i, name in enumerate(STEPS):
        if i < current:
            parts.append(f"✓ {name}")
        elif i == current:
            parts.append(f"<b>{i + 1}. {name}</b>")
        else:
            parts.append(f"<span class='muted'>{i + 1}. {name}</span>")
    st.markdown(" &nbsp;›&nbsp; ".join(parts), unsafe_allow_html=True)


def swatch(colour: str) -> str:
    """The roof's map colour. Decorative: the roof's name says which one it is."""
    return (
        f"<span class='swatch' aria-hidden='true' "
        f"style='color:{colour};font-size:1.1em'>■</span>"
    )


def html(column, text: str) -> None:
    column.markdown(text, unsafe_allow_html=True)


def face_table(roof: SelectedRoof, roof_no: int | None) -> None:
    """A roof's faces as a table, for an added roof (roof_no, 0-based) or the
    suggested one (None). Google's faces have an Include switch (the keyboard way
    to do what clicking their label on the map does); own faces can be deleted."""
    suggested = roof_no is None
    roof_id = CANDIDATE if suggested else roof.id
    key = "cand" if suggested else str(roof_no)
    with st.container(key=f"facehead_{key}"):
        cols = st.columns(FACE_COLUMNS, vertical_alignment="center")
        headers = ["Faces towards", "Pitch", "Area", "Source", "Include"]
        aligns = ["", "num", "num", "", ""]
        for col, label, align in zip(cols, headers, aligns, strict=False):
            html(col, f"<div class='colhead {align}'>{label}</div>")

    for j, face in enumerate(roof.faces):
        roof_name = "suggested roof" if suggested else f"roof {roof_no + 1}"
        with st.container(key=f"facerow_{key}_{j}"):
            cols = st.columns(FACE_COLUMNS, vertical_alignment="center")
            direction = orientation_label(face)
            azimuth = (
                f" {face.azimuth_degrees:.0f}°"
                if face.azimuth_degrees is not None and direction != "flat"
                else ""
            )
            html(cols[0], f"<span class='cell'><b>{direction}</b>{azimuth}</span>")
            pitch = (
                f"{face.pitch_degrees:.0f}°" if face.pitch_degrees is not None else "–"
            )
            html(cols[1], f"<div class='cell num'>{pitch}</div>")
            html(cols[2], f"<div class='cell num'>{face.area_m2:.1f} m²</div>")
            source = "excluded" if face.excluded else face.source.value
            background, text = (
                EXCLUDED_STYLE if face.excluded else SOURCE_STYLES[face.source]
            )
            html(
                cols[3],
                f"<span class='cell badge' style='background:{background};"
                f"color:{text}'>{source}</span>",
            )
            if face.original is not None:  # Google's: switch it on or off
                switch_key = face_switch_key(roof_id, j)
                cols[4].toggle(
                    face_action_label("Include", roof_name, j + 1, face),
                    value=not face.excluded,
                    key=switch_key,
                    label_visibility="collapsed",
                    help="Include this face, or switch it off if it isn't yours",
                    on_change=on_candidate_switch if suggested else on_face_switch,
                    args=(j, switch_key) if suggested else (roof.id, j, switch_key),
                )
            else:  # the homeowner's own: delete it
                cols[4].button(
                    face_action_label("Delete", roof_name, j + 1, face),
                    icon=":material/delete:",
                    key=f"facedelete_{key}_{j}",
                    type="tertiary",
                    help="Delete this face",
                    on_click=on_delete_face,
                    args=(roof.id, j),
                )
            if not suggested and cols[5].button(
                face_action_label("Edit", roof_name, j + 1, face),
                icon=":material/edit:",
                key=f"faceedit_{key}_{j}",
                type="tertiary",
                help="Edit this face",
            ):
                face_dialog(roof.id, j)

    if not suggested and st.button(
        "Add a roof face",
        icon=":material/add:",
        key=f"addface_{key}",
        type="tertiary",
    ):
        face_dialog(roof.id, None)


# --- Header ----------------------------------------------------------------------


# The account manager area has no link on the homeowner pages (where it goes is
# still to be decided); it opens at ?view=manager.
MANAGER_VIEW = "manager"


def leave_manager_area() -> None:
    state.view = "homeowner"
    st.query_params.pop("view", None)


def lock_manager_area() -> None:
    state.manager_unlocked = False
    leave_manager_area()


if st.query_params.get("view") == MANAGER_VIEW:
    state.view = MANAGER_VIEW

title_col, manager_col = st.columns([4, 1], vertical_alignment="center")
title_col.title("RoofSense")
if state.view == MANAGER_VIEW:
    with manager_col, st.container(horizontal=True, horizontal_alignment="right"):
        st.button(
            "Homeowner form",
            icon=":material/arrow_back:",
            type="tertiary",
            on_click=leave_manager_area,
        )
        if state.manager_unlocked:
            st.button("Lock", icon=":material/lock:", on_click=lock_manager_area)

# --- Account manager area ------------------------------------------------------

if state.view == MANAGER_VIEW:
    if not state.manager_unlocked:
        show_login(settings.manager_password)
    else:
        try:
            show_enquiries(database(settings.database_url))
        except StorageError:
            st.error("The database could not be opened.")
    st.stop()

# --- Step 1: address -----------------------------------------------------------

if state.address is None:
    progress(0)
    st.markdown("Enter your address and we'll look up your roof for you.")
    st.caption(
        "Your address is used to find your roof on the map and is recorded "
        "when you submit your enquiry for a quote."
    )
    query = current_query(ADDRESS_INPUT_KEY)
    try:
        suggestions = address_suggestions(query, state.address_session)
        suggestions_failed = False
    except GoogleApiError as exc:
        log.warning("Address suggestions failed: %s", exc)
        suggestions, suggestions_failed = [], True

    events = address_input(
        label="Your address",
        label_visible=False,  # the line above already asks for it
        placeholder="Type your address",
        suggestions=suggestions,
        for_query=query,
        key=ADDRESS_INPUT_KEY,
    )
    query = events.query or query
    # A picked suggestion counts only while the field still shows it: if the
    # homeowner added a house number, the text they typed is looked up instead.
    chosen: AddressSuggestion | None = (
        events.chosen
        if events.chosen and events.chosen.text.strip() == query.strip()
        else None
    )

    if suggestions_failed:
        st.caption(
            "Address suggestions are unavailable right now. Type your full address "
            "and press Find my roof."
        )
    elif not suggestions and len(query.strip()) >= MIN_SUGGESTION_CHARS:
        st.caption(
            "No matching address in Germany yet. Keep typing or press Find my roof."
        )

    # Only the button looks the address up: picking a suggestion or pressing
    # Enter just fills the field.
    if not st.button("Find my roof", type="primary"):
        st.stop()

    try:
        with httpx.Client(timeout=HTTP_TIMEOUT_S) as client:
            if chosen is not None:
                state.address = locate_place(
                    client, chosen.place_id, settings.google_maps_api_key
                )
            else:
                state.address = locate_address(
                    client, query, settings.google_maps_api_key
                )
        state.address_session = str(uuid4())  # the search session ends here
    except (EmptyAddressError, UnsupportedCountryError) as exc:
        st.warning(str(exc))
        st.stop()
    except AddressNotFoundError:
        st.warning(
            "We couldn't find that address. Please check the spelling and try again."
        )
        st.stop()
    except GoogleApiError as exc:
        log.warning("Address lookup failed: %s", exc)  # technical detail: log only
        st.error("We couldn't look up your address right now. Please try again later.")
        st.stop()

    # Candidate: the building closest to the address. The homeowner confirms or corrects.
    find_candidate_at(
        LatLng(latitude=state.address.latitude, longitude=state.address.longitude),
        "We couldn't find roof data at your address. Please click on your roof on the map.",
        from_address=True,
    )
    st.rerun()  # show step 2 with a fresh layout

address: GeocodedAddress = state.address
candidate: RoofLookup | None = state.candidate
roofs: list[SelectedRoof] = state.roofs

# --- Step 3: energy use (after the roofs) --------------------------------------

if state.step == STEP_ENERGY:
    progress(2)
    st.subheader("Your energy use today")
    st.caption("This helps us plan the right system for you.")
    draft = state.energy_draft
    # After a first "Continue", re-check on every change so fixed answers clear.
    errors = energy_problems(live_energy_answers(draft)) if state.energy_checked else {}

    draft["household_size"] = st.number_input(
        "People in your household",
        step=1,  # whole people; the range is checked by our rule (1-100)
        value=draft.get("household_size"),
        placeholder="e.g. 3",
        key="energy_household",
        width=220,
    )
    field_error(errors, "household_size")
    draft["heating"] = st.pills(
        "How is your home heated?",
        list(Heating),
        selection_mode="multi",
        default=draft.get("heating", []),
        help="Choose all that apply.",
        key="energy_heating",
    )
    field_error(errors, "heating")
    if draft["heating"] and Heating.HEAT_PUMP not in draft["heating"]:
        draft["heat_pump_plan"] = st.segmented_control(
            "Planning to switch to a heat pump?",
            list(HeatPumpPlan),
            default=draft.get("heat_pump_plan"),
            key="energy_heat_pump",
        )
        field_error(errors, "heat_pump_plan")
    draft["electric_car"] = st.segmented_control(
        "Do you have an electric car?",
        list(ElectricCar),
        default=draft.get("electric_car"),
        key="energy_car",
    )
    field_error(errors, "electric_car")
    if draft["electric_car"] in (ElectricCar.HAVE, ElectricCar.PLANNING):
        draft["car_km_per_year"] = st.number_input(
            "Kilometres driven per year (optional)",
            min_value=0,
            step=1000,
            value=draft.get("car_km_per_year"),
            placeholder="e.g. 12000",
            key="energy_car_km",
            width=220,
        )
        field_error(errors, "car_km_per_year")
    draft["battery_interest"] = st.segmented_control(
        "Interested in a home battery?",
        list(BatteryInterest),
        default=draft.get("battery_interest"),
        key="energy_battery",
    )
    field_error(errors, "battery_interest")

    st.markdown("**From your electricity bill** (optional)")
    kwh_col, price_col = st.columns(2)
    draft["annual_kwh"] = kwh_col.number_input(
        "Annual electricity use (kWh)",
        min_value=0.0,
        step=100.0,
        format="%.0f",
        value=draft.get("annual_kwh"),
        placeholder="e.g. 3800",
        key="energy_kwh",
    )
    with kwh_col:
        field_error(errors, "annual_kwh")
    draft["price_ct_per_kwh"] = price_col.number_input(
        "Price per kWh (ct)",
        min_value=0.0,
        step=0.5,
        format="%.1f",
        value=draft.get("price_ct_per_kwh"),
        placeholder="e.g. 35",
        key="energy_price",
    )
    with price_col:
        field_error(errors, "price_ct_per_kwh")

    back_col, next_col = st.columns(2)
    back_col.button(
        "Back to your roofs",
        icon=":material/arrow_back:",
        on_click=go_to,
        args=(STEP_ROOFS,),
        width="stretch",
    )
    if next_col.button(
        "Continue", type="primary", icon=":material/arrow_forward:", width="stretch"
    ):
        state.energy_checked = True
        try:
            state.energy = make_energy_profile(**energy_answers(draft))
        except EnergyValidationError:
            st.rerun()  # show each problem under its question
        else:
            go_to(STEP_CONTACT)
            st.rerun()
    if errors:
        count = len(errors)
        st.error(
            f"Please check the {count} {'answer' if count == 1 else 'answers'} "
            "marked above.",
            icon=":material/error:",
        )
    st.stop()

# --- Step 4: contact, then save --------------------------------------------------

if state.step == STEP_CONTACT:
    progress(3)
    st.subheader("How can we reach you?")
    st.caption(
        "One of our experts will review your roof and energy data and email you shortly."
    )
    draft = state.contact_draft
    draft["name"] = st.text_input(
        "Your name",
        value=draft.get("name", ""),
        placeholder="How may we address you?",
        autocomplete="name",
        key="contact_name",
    )
    draft["email"] = st.text_input(
        "Email address",
        value=draft.get("email", ""),
        placeholder="name@example.com",
        autocomplete="email",
        key="contact_email",
    )
    draft["consent"] = st.checkbox(
        CONSENT_TEXT, value=draft.get("consent", False), key="contact_consent"
    )

    back_col, next_col = st.columns(2)
    back_col.button(
        "Back to your energy use",
        icon=":material/arrow_back:",
        on_click=go_to,
        args=(STEP_ENERGY,),
        width="stretch",
    )
    if next_col.button(
        "Send my enquiry", type="primary", icon=":material/send:", width="stretch"
    ):
        try:
            contact = make_contact(
                name=draft["name"], email=draft["email"], consent=draft["consent"]
            )
        except ContactValidationError as exc:
            st.error("\n".join(f"- {p}" for p in exc.problems))
            st.stop()
        try:
            submission = Submission(
                address=state.address,
                roofs=roofs_to_submit(state.roofs),
                energy=state.energy,
                contact=contact,
            )
            save_submission(
                database(settings.database_url), submission, now=datetime.now(UTC)
            )
        except DuplicateEmailError:
            st.warning(
                f"We already have an enquiry for **{contact.email}**. Your account "
                "manager will be in touch - there's no need to send it again.",
                icon=":material/mark_email_read:",
            )
        except StorageError:
            st.error(
                "We couldn't save your enquiry right now. Please try again in a few "
                "minutes - your answers are still here."
            )
        else:
            state.submitted_email = contact.email
            go_to(STEP_DONE)
            st.rerun()
    st.stop()

if state.step == STEP_DONE:
    progress(len(STEPS))
    st.success(
        f"We'll email you at **{state.submitted_email}**, usually within "
        f"{ENQUIRY_RESPONSE_BUSINESS_DAYS} business days.",
        title="Thank you - your enquiry has been sent",
        icon=":material/check_circle:",
    )
    st.stop()

# --- Step 2: pick roofs on the map ---------------------------------------------

progress(1)
addr_col, change_col = st.columns([6, 1], vertical_alignment="center")
addr_col.markdown(f":material/location_on: **{address.formatted_address}**")
if change_col.button("Back", width="stretch"):
    if state.roofs:
        confirm_change_address()  # roofs would be lost: ask first
    else:
        on_change_address()
        st.rerun()

map_col, panel_col = st.columns([5, 4], gap="large")

with map_col:
    events = roof_map(
        browser_key=settings.google_maps_browser_key,
        center=LatLng(latitude=address.latitude, longitude=address.longitude),
        zoom=MAP_ZOOM,
        layers=map_layers(
            roofs,
            candidate=candidate.building if candidate else None,
            click=candidate.search_point if candidate else None,
            candidate_excluded=state.candidate_excluded,
        ),
        height=MAP_HEIGHT_PX,
        # New map per address, so it starts centred on the new address.
        key=f"map_{address.latitude}_{address.longitude}",
    )

# Map events arrive once (one run each), so there's nothing to de-duplicate.
if events.face:
    on_toggle_face(*events.face)
    st.rerun()  # redraw the map and the list with the face switched
elif events.outline:
    drawn_roof_dialog(events.outline)
elif events.click:
    find_candidate_at(
        events.click,
        "No roof found where you clicked. Try clicking closer to the centre of a roof.",
    )
    st.rerun()  # redraw map and panel with the new candidate

with panel_col:
    st.markdown("**Select roofs that belong to you**")
    if not events.failed:
        st.caption(
            "Click your roof on the map to select it. Arrows show which way each "
            "roof face slopes."
        )
    if events.failed:
        st.warning(
            "The map couldn't be loaded, so you can't click or draw your roof. "
            "Add it by hand instead: add a roof, then its faces (direction, pitch "
            "and area).",
            icon=":material/map:",
        )
        st.button(
            "Add a roof by hand",
            icon=":material/add:",
            on_click=on_add_by_hand,
            type="primary",
        )

    # The roof Google found where we looked: the decision comes first.
    if state.lookup_message:
        level, text = state.lookup_message
        getattr(st, level)(text)

    if candidate:
        building = candidate.building
        already_added = any(r.id == building.id for r in roofs)
        # The suggestion as it would be added: without the faces switched off.
        suggested = suggested_roof(building, state.candidate_excluded)
        # Its colour in the list: the next one, or its own once it's added.
        colour_index = next(
            (i for i, r in enumerate(roofs) if r.id == building.id), len(roofs)
        )
        nothing_left = not included_faces(suggested)
        # Far from where we looked, it may be a shed or the neighbour's roof: ask
        # first, and don't make adding it the main action.
        far_note = (
            None
            if already_added
            else far_roof_note(candidate, map_failed=events.failed)
        )
        if far_note:
            st.warning(far_note, icon=":material/help:")
        date = (
            building.imagery_date.strftime("%B %Y")
            if building.imagery_date
            else "unknown date"
        )
        st.markdown(
            f"{swatch(roof_colour(colour_index))} <b>Suggested roof</b> "
            f"<span class='muted'>· {total_area_m2([suggested]):.0f} m²</span><br>"
            f"<small class='muted'>Satellite data: "
            f"{building.imagery_quality.lower()} quality, {date}</small>",
            unsafe_allow_html=True,
        )
        if already_added:
            st.caption("Added to your roofs - select another roof.")
        else:
            face_table(suggested, None)
        covering = [] if already_added else drawn_roofs_covering(roofs, building)
        if covering:
            st.button(
                f"Replace {roof_names(covering)}",
                on_click=on_replace,
                args=(building, covering),
                type="secondary" if far_note else "primary",
                width="stretch",
                disabled=nothing_left,
            )
        elif not already_added:
            st.button(
                "Add to your roofs",
                icon=":material/add:",
                disabled=nothing_left,
                on_click=on_add,
                args=(building,),
                type="secondary" if far_note else "primary",
                width="stretch",
            )
        if covering:
            st.warning(
                f"You already drew this roof as {roof_names(covering)}. Adding it "
                "again would count its area twice. Replace your drawing with "
                "Google's data, or add it anyway if it really is a separate roof.",
                icon=":material/warning:",
            )
            st.button(
                "Add anyway",
                on_click=on_add,
                args=(building,),
                type="tertiary",
                key="add_anyway",
            )

    if not events.failed:
        with st.expander(
            "Roof or wing missing? Draw it yourself", icon=":material/draw:"
        ):
            st.markdown(
                "1. Click the :material/pentagon: button at the top left of the map.\n"
                "2. Click each corner of the roof on the map.\n"
                "3. Click the first corner again, or **Finish**. We'll ask a few "
                "quick questions. **Cancel** or Esc stops drawing."
            )

    # The homeowner's selection.
    st.divider()
    head_col, total_col = st.columns([3, 2], vertical_alignment="bottom")
    head_col.markdown(f"#### Your roofs ({len(roofs)})")
    # Inline, not a toast: stays readable and is announced as a status.
    if notice := state.pop("notice", None):
        st.success(notice, icon=":material/check:")
    if roofs:
        html(
            total_col,
            f"<div class='num'>Total <b>{total_area_m2(roofs):.0f} m²</b></div>",
        )
    else:
        st.caption("No roofs added yet.")

    for i, roof in enumerate(roofs):
        colour = roof_colour(i)
        name_col, remove_col = st.columns([6, 1], vertical_alignment="center")
        html(
            name_col,
            f"{swatch(colour)} <b>Roof {i + 1}</b> "
            f"<span class='muted'>· {total_area_m2([roof]):.0f} m²</span>",
        )
        remove_col.button(
            f"Remove roof {i + 1}",
            icon=":material/delete:",
            key=f"roofremove_{i}",
            on_click=on_remove,
            args=(roof.id,),
            type="tertiary",
            help="Remove this roof",
        )
        face_table(roof, i)

    # Next step - only with at least one roof face to quote on.
    st.divider()
    ready = can_continue(roofs)
    st.button(
        "Continue to energy use",
        type="primary",
        icon=":material/arrow_forward:",
        on_click=go_to,
        args=(STEP_ENERGY,),
        disabled=not ready,
        width="stretch",
    )
    if not ready:
        # Visible text, not a tooltip: a disabled button can't be focused or tapped.
        st.caption(continue_hint(roofs, map_failed=events.failed))
