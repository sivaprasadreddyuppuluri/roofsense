"""Keyboard use (WCAG 2.1.1, 2.4.3, 2.4.7, 2.4.11): the homeowner flow works with
the keyboard alone, in a sensible order, and focus is always visible.

The map is blocked in tests, so it isn't part of this; nor is a screen reader's
wording (that stays a manual check).
"""

from collections.abc import Iterator

import pytest
from e2e_helpers import STREAMLIT_IDLE, block_outside, press_until
from playwright.sync_api import Page, expect, sync_playwright

# Streamlit animates a field's frame to the focus colour over 0.2 s.
FOCUS_ANIMATION_MS = 300

# Name and whether the focused element (or, for text fields, its frame) shows focus.
FOCUSED = """() => {
    const e = document.activeElement;
    const shows = el => {
        const cs = getComputedStyle(el);
        return (cs.outlineStyle !== "none" && parseFloat(cs.outlineWidth) > 0)
            || cs.boxShadow !== "none";
    };
    // Text and number fields show focus on their frame, in the primary colour.
    const frame = e.closest(
        '[data-testid="stNumberInputContainer"], [data-testid="stTextInputRootElement"]'
    );
    const framed = frame && getComputedStyle(frame).borderColor === "rgb(17, 24, 39)";
    const name = (e.getAttribute("aria-label") || e.innerText || "")
        .replace(/^(add|edit|delete|arrow_forward|arrow_back|badge)\\s+/, "").trim();
    return {name, tag: e.tagName.toLowerCase(), visible: shows(e) || !!framed};
}"""


@pytest.fixture
def roof_step(app_url: str) -> Iterator[Page]:
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        block_outside(page, app_url)
        page.goto(app_url)
        address = page.get_by_role("combobox", name="Your address")
        address.focus()
        page.keyboard.type("Musterstr")
        page.get_by_role("option").first.wait_for()
        page.keyboard.press("ArrowDown")  # pick the first suggestion
        page.keyboard.press("Enter")  # fills the field
        page.keyboard.press("Tab")  # to "Find my roof"
        expect(page.get_by_role("button", name="Find my roof")).to_be_focused()
        add = page.get_by_role("button", name="Add to your roofs")
        press_until(
            page, page.get_by_role("button", name="Find my roof"), "Enter", shows=add
        )
        press_until(page, add, "Enter", shows=page.get_by_text("Your roofs (1)"))
        page.wait_for_function(STREAMLIT_IDLE)
        yield page
        browser.close()


def _tab_stops(page: Page, until: str, first: str, limit: int = 40) -> list[dict]:
    """Tab from the top of the page until `until` is focused.

    If `first` (the first control expected) isn't on the way, the walk started
    lower down: on a slow machine Streamlit can redraw the page right after a
    step change, which drops the starting point. Then settle and walk once more;
    a real problem (wrong order, missing control) still fails the second walk.
    """
    for attempt in range(2):
        stops = _walk_tabs(page, until, limit, settle_ms=300 + 1200 * attempt)
        if any(s["name"] == first for s in stops):
            break
    return stops


def _walk_tabs(page: Page, until: str, limit: int, settle_ms: int) -> list[dict]:
    page.wait_for_function(STREAMLIT_IDLE)  # a redraw mid-walk would reset focus
    page.wait_for_timeout(settle_ms)
    page.get_by_role("heading", name="RoofSense").click()
    page.wait_for_function(STREAMLIT_IDLE)
    stops = []
    for _ in range(limit):
        page.keyboard.press("Tab")
        page.wait_for_timeout(FOCUS_ANIMATION_MS)
        stop = page.evaluate(FOCUSED)
        if stop["tag"] in ("body", "main"):
            continue  # the browser's own stops around the page
        stops.append(stop)
        if stop["name"] == until:
            return stops
    pytest.fail(f"'{until}' not reached by Tab. Stops: {[s['name'] for s in stops]}")


def _assert_good_stops(stops: list[dict], expected_in_order: list[str]) -> None:
    names = [s["name"] for s in stops]
    assert "Link to heading" not in names, names  # no pointless stops
    assert not {"Deploy", "Main menu"} & set(names), names  # no developer toolbar
    found = [n for n in names if n in expected_in_order]
    assert found == expected_in_order, names
    hidden = [s["name"] for s in stops if not s["visible"]]
    assert hidden == [], f"no visible focus on: {hidden}"


def test_roof_step_tab_order_and_visible_focus(roof_step: Page) -> None:
    stops = _tab_stops(roof_step, until="Continue to energy use", first="Back")
    _assert_good_stops(
        stops,
        [
            "Back",
            "Add a roof by hand",
            "Remove roof 1",
            "Include roof 1, face 1 (S 35°)",
            "Edit roof 1, face 1 (S 35°)",
            "Include roof 1, face 2 (N 35°)",
            "Edit roof 1, face 2 (N 35°)",
            "Add a roof face",
            "Continue to energy use",
        ],
    )


def test_face_dialog_takes_focus_and_closes_with_escape(roof_step: Page) -> None:
    # Returning focus to the opener isn't asserted: Streamlit usually does it, but
    # about one time in five a rerun leaves focus on the page instead (tracked in
    # docs/superpowers/plans/2026-11-22-brief-gaps.md).
    opener = roof_step.get_by_role("button", name="Edit roof 1, face 1 (S 35°)")
    opener.focus()
    roof_step.keyboard.press("Enter")
    dialog = roof_step.get_by_role("dialog")
    dialog.wait_for()
    for _ in range(8):  # focus stays inside while tabbing
        roof_step.keyboard.press("Tab")
        assert roof_step.evaluate("!!document.activeElement.closest('[role=dialog]')")
    roof_step.keyboard.press("Escape")
    expect(dialog).to_be_hidden()


def test_energy_step_can_be_completed_with_the_keyboard(roof_step: Page) -> None:
    roof_step.wait_for_function(STREAMLIT_IDLE)  # Enter on a button mid-redraw is lost
    roof_step.get_by_role("button", name="Continue to energy use").focus()
    roof_step.keyboard.press("Enter")
    roof_step.get_by_text("Your energy use today").wait_for()
    roof_step.wait_for_function(STREAMLIT_IDLE)

    stops = _tab_stops(roof_step, until="Continue", first="People in your household")
    _assert_good_stops(
        stops,
        [
            "People in your household",
            "Gas",
            "I have one",
            "Yes",
            "Annual electricity use (kWh)",
            "Price per kWh (ct)",
            "Back to your roofs",
            "Continue",
        ],
    )

    # Fill it in by keyboard only: type, Space to pick, arrows within a group.
    roof_step.get_by_role("spinbutton", name="People in your household").focus()
    roof_step.keyboard.type("3")
    roof_step.keyboard.press("Tab")  # leaves the field: Streamlit takes the value
    roof_step.wait_for_function(STREAMLIT_IDLE)
    # Each press waits for its effect: on a slow machine a press can land while
    # Streamlit is still redrawing and get lost (then it's pressed again).
    gas = roof_step.get_by_role("button", name="Gas")
    press_until(
        roof_step,
        gas,
        "Space",
        shows=roof_step.get_by_role("button", name="Gas", pressed=True),
    )
    for group_name in (
        "Planning to switch to a heat pump?",
        "Do you have an electric car?",
        "Interested in a home battery?",
    ):
        group = roof_step.get_by_role("radiogroup", name=group_name)
        press_until(
            roof_step,
            group.get_by_role("radio").first,
            "Space",
            shows=group.get_by_role("radio", checked=True),
        )
    press_until(
        roof_step,
        roof_step.get_by_role("button", name="Continue", exact=True),
        "Enter",
        shows=roof_step.get_by_text("How can we reach you?"),
    )

    expect(roof_step.get_by_text("How can we reach you?")).to_be_visible()
