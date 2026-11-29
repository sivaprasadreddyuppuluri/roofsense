"""AC6: until a roof is added, "Continue" is disabled and a visible hint says how
to add one. No contact address or other offer is shown instead (not in the brief)."""

import pytest
from e2e_helpers import STREAMLIT_IDLE, block_outside, box_of, click_until
from playwright.sync_api import Page, expect, sync_playwright

NO_ROOF_HINT = "Add at least one roof to continue"
ALL_OFF_HINT = "All your roof faces are switched off"
MAP_FAILED = "The map couldn't be loaded"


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
        click_until(
            page,
            page.get_by_role("button", name="Find my roof"),
            shows=page.get_by_role("button", name="Add to your roofs"),
        )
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
    click_until(
        roof_step,
        roof_step.get_by_role("button", name="Add to your roofs"),
        shows=roof_step.get_by_text("Your roofs (1)"),
    )
    roof_step.wait_for_function(STREAMLIT_IDLE)
    expect(roof_step.get_by_text(NO_ROOF_HINT)).to_have_count(0)
    expect(
        roof_step.get_by_role("button", name="Continue to energy use")
    ).to_be_enabled()


def _flip(switch) -> None:
    """Click a Streamlit toggle: its label, which takes the clicks for the input."""
    switch.locator("xpath=ancestor::label[1]").click()


def test_switching_google_faces_off_and_on(roof_step: Page) -> None:
    click_until(
        roof_step,
        roof_step.get_by_role("button", name="Add to your roofs"),
        shows=roof_step.get_by_text("Your roofs (1)"),
    )
    north = roof_step.get_by_role("switch", name="Include roof 1, face 2 (N 35°)")
    expect(north).to_be_checked()

    _flip(north)
    roof_step.wait_for_function(STREAMLIT_IDLE)
    north = roof_step.get_by_role("switch", name="Include roof 1, face 2 (N 35°)")
    expect(north).not_to_be_checked()
    expect(roof_step.get_by_text("Total 60 m²")).to_be_visible()  # only the S face
    expect(roof_step.get_by_text("excluded", exact=True)).to_be_visible()

    _flip(north)  # and back on
    roof_step.wait_for_function(STREAMLIT_IDLE)
    expect(roof_step.get_by_text("Total 120 m²")).to_be_visible()


def test_hint_when_every_face_is_switched_off(roof_step: Page) -> None:
    click_until(
        roof_step,
        roof_step.get_by_role("button", name="Add to your roofs"),
        shows=roof_step.get_by_text("Your roofs (1)"),
    )
    roof_step.wait_for_function(STREAMLIT_IDLE)
    for face in ("face 1 (S 35°)", "face 2 (N 35°)"):
        _flip(roof_step.get_by_role("switch", name=f"Include roof 1, {face}"))
        roof_step.wait_for_function(STREAMLIT_IDLE)
    expect(roof_step.get_by_text(ALL_OFF_HINT)).to_be_visible()
    expect(roof_step.get_by_text(NO_ROOF_HINT)).to_have_count(0)
    expect(
        roof_step.get_by_role("button", name="Continue to energy use")
    ).to_be_disabled()


def test_map_failure_is_explained_with_a_way_forward(roof_step: Page) -> None:
    expect(roof_step.get_by_text(MAP_FAILED)).to_be_visible()
    expect(roof_step.get_by_role("button", name="Add a roof by hand")).to_be_visible()
    # The no-roof hint mustn't point to map controls that aren't there.
    expect(roof_step.get_by_text("click your roof on the map")).to_have_count(0)


def test_a_roof_entered_by_hand_lets_the_homeowner_continue(roof_step: Page) -> None:
    click_until(
        roof_step,
        roof_step.get_by_role("button", name="Add a roof by hand"),
        shows=roof_step.get_by_text("Your roofs (1)"),
    )
    click_until(
        roof_step,
        roof_step.get_by_role("button", name="Add a roof face"),
        shows=roof_step.get_by_role("dialog"),
    )
    dialog = roof_step.get_by_role("dialog")
    dialog.get_by_role("radio", name="S", exact=True).click()  # faces south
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
    click_until(
        roof_step,
        roof_step.get_by_role("button", name="Add to your roofs"),
        shows=roof_step.get_by_text("Your roofs (1)"),
    )
    roof_step.wait_for_function(STREAMLIT_IDLE)

    expect(
        roof_step.get_by_role("status").filter(has_text="Roof added")
    ).to_be_visible()
    expect(roof_step.locator('[data-testid="stToast"]')).to_have_count(0)


# --- Is Google's nearest roof really the house? --------------------------------------


def _find(page: Page, address: str) -> None:
    box = page.get_by_role("combobox", name="Your address")
    box.press_sequentially(address)
    box.press("Escape")
    click_until(
        page,
        page.get_by_role("button", name="Find my roof"),
        shows=page.get_by_text("Select roofs that belong to you"),
    )
    page.wait_for_function(STREAMLIT_IDLE)


@pytest.fixture
def fresh_page(app_url: str):
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        block_outside(page, app_url)
        page.goto(app_url)
        page.get_by_role("combobox", name="Your address").wait_for()
        yield page
        browser.close()


def test_far_roof_asks_first_and_does_not_push_adding_it(fresh_page: Page) -> None:
    _find(fresh_page, "Gartenweg 1, 12345 Musterstadt")

    question = fresh_page.get_by_text("Is it your house?")
    expect(question).to_contain_text("11 m from your address")
    expect(question).not_to_contain_text("where you clicked")
    add = fresh_page.get_by_role("button", name="Add to your roofs")
    expect(add).to_have_attribute("kind", "secondary")  # not the main action
    # The question comes before the button, so it's read first.
    box = fresh_page.locator('[data-testid="stAlertContainer"]').filter(
        has_text="Is it your house?"
    )
    question_box, add_box = box_of(fresh_page, box), box_of(fresh_page, add)
    assert question_box["y"] < add_box["y"]


def test_roof_at_the_address_is_offered_directly(fresh_page: Page) -> None:
    _find(fresh_page, "Musterstraße 1, 12345 Musterstadt")

    expect(fresh_page.get_by_text("Is it your house?")).to_have_count(0)
    expect(
        fresh_page.get_by_role("button", name="Add to your roofs")
    ).to_have_attribute("kind", "primary")


# --- Energy step: errors next to the question they belong to -------------------------


def test_energy_errors_appear_under_their_questions_and_clear_when_answered(
    roof_step: Page,
) -> None:
    _to_energy_step(roof_step)
    people_error = roof_step.get_by_text("Please enter how many people live")
    click_until(
        roof_step,
        roof_step.get_by_role("button", name="Continue", exact=True),
        shows=people_error,
    )
    roof_step.wait_for_function(STREAMLIT_IDLE)

    def y(locator) -> float:
        return box_of(roof_step, locator)["y"]

    people = roof_step.get_by_role("spinbutton", name="People in your household")
    heating_label = roof_step.get_by_text("How is your home heated?")
    # Under its field, before the next question.
    assert y(people) < y(people_error) < y(heating_label)
    expect(
        roof_step.get_by_text("Please check the 4 answers marked above")
    ).to_be_visible()

    people.fill("3")
    people.press("Enter")
    roof_step.wait_for_function(STREAMLIT_IDLE)
    expect(people_error).to_have_count(0)
    expect(
        roof_step.get_by_text("Please check the 3 answers marked above")
    ).to_be_visible()


def test_switching_off_a_suggested_face_keeps_the_list_and_leaves_it_out_when_added(
    roof_step: Page,
) -> None:
    south = roof_step.get_by_role(
        "switch", name="Include suggested roof, face 1 (S 35°)"
    )
    north = roof_step.get_by_role(
        "switch", name="Include suggested roof, face 2 (N 35°)"
    )
    _flip(south)
    roof_step.wait_for_function(STREAMLIT_IDLE)

    # The suggestion's list stays as it is; only the switch changed.
    expect(south).not_to_be_checked()
    expect(north).to_be_checked()

    click_until(
        roof_step,
        roof_step.get_by_role("button", name="Add to your roofs"),
        shows=roof_step.get_by_text("Your roofs (1)"),
    )
    roof_step.wait_for_function(STREAMLIT_IDLE)
    expect(
        roof_step.get_by_role("switch", name="Include roof 1, face 1 (N 35°)")
    ).to_be_checked()
    expect(
        roof_step.get_by_role("switch", name="Include roof 1, face 2 (N 35°)")
    ).to_have_count(0)
    expect(roof_step.get_by_text("excluded", exact=True)).to_have_count(0)


def test_energy_number_fields_are_plain_and_large_households_are_fine(
    roof_step: Page,
) -> None:
    _to_energy_step(roof_step)
    roof_step.get_by_role(
        "radiogroup", name="Do you have an electric car?"
    ).get_by_text("I have one", exact=True).click()  # shows the kilometres field too
    roof_step.wait_for_function(STREAMLIT_IDLE)
    people = roof_step.get_by_role("spinbutton", name="People in your household")
    people.fill("100")  # typing shows Streamlit's hint, unless hidden

    for key in ("energy_household", "energy_car_km", "energy_kwh", "energy_price"):
        field = roof_step.locator(f".st-key-{key}")
        for extra in (
            "stNumberInputClearButton",
            "stNumberInputStepDown",
            "stNumberInputStepUp",
            "InputInstructions",
        ):
            expect(field.get_by_test_id(extra)).to_be_hidden()
    km = box_of(roof_step, roof_step.locator(".st-key-energy_car_km"))
    household = box_of(roof_step, roof_step.locator(".st-key-energy_household"))
    assert km["width"] == household["width"]

    people.press("Tab")
    roof_step.wait_for_function(STREAMLIT_IDLE)
    expect(roof_step.get_by_text("outside the allowed range")).to_have_count(0)
    expect(roof_step.get_by_text("between 1 and 100")).to_have_count(0)


def test_back_asks_before_removing_added_roofs(roof_step: Page) -> None:
    click_until(
        roof_step,
        roof_step.get_by_role("button", name="Add to your roofs"),
        shows=roof_step.get_by_text("Your roofs (1)"),
    )
    roof_step.wait_for_function(STREAMLIT_IDLE)

    click_until(
        roof_step,
        roof_step.get_by_role("button", name="Back"),
        shows=roof_step.get_by_role("dialog"),
    )
    dialog = roof_step.get_by_role("dialog")
    expect(dialog).to_contain_text("Your roofs will be removed")
    dialog.get_by_role("button", name="Cancel").click()
    expect(dialog).to_be_hidden()
    expect(roof_step.get_by_text("Your roofs (1)")).to_be_visible()  # kept

    click_until(
        roof_step,
        roof_step.get_by_role("button", name="Back"),
        shows=roof_step.get_by_role("dialog"),
    )
    click_until(
        roof_step,
        roof_step.get_by_role("dialog").get_by_role("button", name="Change address"),
        shows=roof_step.get_by_role("button", name="Find my roof"),
    )


def test_back_without_roofs_goes_straight_back(roof_step: Page) -> None:
    click_until(
        roof_step,
        roof_step.get_by_role("button", name="Back"),
        shows=roof_step.get_by_role("button", name="Find my roof"),
    )


def _to_energy_step(page: Page) -> None:
    """Add the suggested roof and go on to the energy step, robust to lost clicks."""
    click_until(
        page,
        page.get_by_role("button", name="Add to your roofs"),
        shows=page.get_by_text("Your roofs (1)"),
    )
    click_until(
        page,
        page.get_by_role("button", name="Continue to energy use"),
        shows=page.get_by_text("Your energy use today"),
    )
    page.wait_for_function(STREAMLIT_IDLE)
