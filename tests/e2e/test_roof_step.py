"""AC6: until a roof is added, "Continue" is disabled and a visible hint says how
to add one. No contact address or other offer is shown instead (not in the brief)."""

import pytest
from e2e_helpers import STREAMLIT_IDLE, block_outside
from playwright.sync_api import Page, expect, sync_playwright

NO_ROOF_HINT = "Add at least one roof to continue"
NO_FACES_HINT = "Your roofs have no faces."


@pytest.fixture
def roof_step(app_url: str):
    """A fresh roof step: Google's building found, no roof added yet."""
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        block_outside(page, app_url)
        page.goto(app_url)
        address = page.get_by_role("combobox", name="Your address")
        address.press_sequentially("Musterstr")
        page.get_by_role("option").first.wait_for()
        address.press("Enter")
        page.get_by_role("button", name="Add this roof").wait_for()
        page.wait_for_function(STREAMLIT_IDLE)
        yield page
        browser.close()


def test_continue_is_disabled_without_a_roof(roof_step: Page) -> None:
    expect(
        roof_step.get_by_role("button", name="Continue to energy use")
    ).to_be_disabled()


def test_a_visible_hint_says_how_to_add_a_roof(roof_step: Page) -> None:
    # The map is blocked here, so the hint points to adding a roof by hand
    # (the variant with the map is covered by the unit tests of continue_hint).
    hint = roof_step.get_by_text(NO_ROOF_HINT)
    expect(hint).to_be_visible()
    expect(hint).to_contain_text("Add a roof by hand")


def test_no_contact_address_or_ground_mounted_offer(roof_step: Page) -> None:
    expect(roof_step.get_by_text("No suitable roof?")).to_have_count(0)
    expect(roof_step.locator('a[href^="mailto:"]')).to_have_count(0)


def test_hint_disappears_once_a_roof_is_added(roof_step: Page) -> None:
    roof_step.get_by_role("button", name="Add this roof").click()
    roof_step.get_by_text("Your roofs (1)").wait_for()
    roof_step.wait_for_function(STREAMLIT_IDLE)
    expect(roof_step.get_by_text(NO_ROOF_HINT)).to_have_count(0)
    expect(
        roof_step.get_by_role("button", name="Continue to energy use")
    ).to_be_enabled()


def test_hint_says_faces_are_missing_when_a_roof_has_none(roof_step: Page) -> None:
    roof_step.get_by_role("button", name="Add this roof").click()
    for face in ("face 2 (N 35°)", "face 1 (S 35°)"):
        roof_step.get_by_role("button", name=f"Delete roof 1, {face}").click()
        roof_step.wait_for_function(STREAMLIT_IDLE)
    expect(roof_step.get_by_text(NO_FACES_HINT)).to_be_visible()
    expect(roof_step.get_by_text(NO_ROOF_HINT)).to_have_count(0)
    expect(
        roof_step.get_by_role("button", name="Continue to energy use")
    ).to_be_disabled()


# The browser tests block Google's map script, so the map always fails to load
# here: exactly the case where homeowners must still get through (AC6, AC12).

MAP_FAILED = "The map couldn't be loaded"


def test_map_failure_is_explained_with_a_way_forward(roof_step: Page) -> None:
    expect(roof_step.get_by_text(MAP_FAILED)).to_be_visible()
    expect(roof_step.get_by_role("button", name="Add a roof by hand")).to_be_visible()
    # The no-roof hint mustn't point to map controls that aren't there.
    expect(roof_step.get_by_text("click your roof on the map")).to_have_count(0)


def test_a_roof_entered_by_hand_lets_the_homeowner_continue(roof_step: Page) -> None:
    roof_step.get_by_role("button", name="Add a roof by hand").click()
    roof_step.get_by_text("Your roofs (1)").wait_for()
    roof_step.get_by_role("button", name="Add a roof face").click()
    dialog = roof_step.get_by_role("dialog")
    dialog.get_by_role("spinbutton", name="Faces towards (azimuth, °)").fill("180")
    dialog.get_by_role("spinbutton", name="Pitch (°)").fill("30")
    dialog.get_by_role("spinbutton", name="Area (m²)").fill("40")
    dialog.get_by_role("button", name="Save").click()
    dialog.wait_for(state="hidden")
    roof_step.wait_for_function(STREAMLIT_IDLE)
    expect(
        roof_step.get_by_role("button", name="Edit roof 1, face 1 (S 30°)")
    ).to_be_visible()
    expect(
        roof_step.get_by_role("button", name="Continue to energy use")
    ).to_be_enabled()


def test_confirmations_are_inline_status_messages_not_toasts(roof_step: Page) -> None:
    # Streamlit's toasts have broken ARIA markup and vanish by themselves; an
    # inline message stays readable and is announced as a status.
    roof_step.get_by_role("button", name="Add this roof").click()
    roof_step.get_by_text("Your roofs (1)").wait_for()
    roof_step.wait_for_function(STREAMLIT_IDLE)

    expect(
        roof_step.get_by_role("status").filter(has_text="Roof added")
    ).to_be_visible()
    expect(roof_step.locator('[data-testid="stToast"]')).to_have_count(0)
