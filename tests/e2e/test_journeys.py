"""End-to-end journeys through the real app, checked against the brief's criteria.

Google is faked (fictional fixtures) and the map is blocked, so these cover what
happens around the map; AC4 (clicking further buildings on the map) is covered by
unit tests only. Typed addresses pick the fake's answers: see fake_google/.
"""

import re
from collections.abc import Iterator
from uuid import uuid4

import pytest
from e2e_helpers import (
    ADMIN_PASSWORD,
    STREAMLIT_IDLE,
    block_outside,
    box_of,
    click_until,
)
from playwright.sync_api import Page, expect, sync_playwright

from roofsense.storage import connect, list_submissions, load_submission

# Money or yield figures the homeowner must never be shown (AC13): a number with a
# currency or yield unit, or words for savings and yield. (Asking for the price
# they pay is fine: that's their input, not a figure shown to them.)
MONEY_OR_YIELD = re.compile(
    r"\d[\d.,]*\s*(€|EUR\b|ct\b|kWp\b|kWh\s*(/|per)\s*(year|yr|a|Jahr)\b)"
    r"|\b(saving|savings|payback|yield|Ersparnis|Ertrag|Rendite)\b",
    re.IGNORECASE,
)


@pytest.fixture
def page(app_url: str) -> Iterator[Page]:
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        block_outside(page, app_url)
        page.goto(app_url)
        page.get_by_role("button", name="Find my roof").wait_for()
        yield page
        browser.close()


def _idle(page: Page) -> None:
    page.wait_for_function(STREAMLIT_IDLE)


def _homeowner_text_is_free_of_money_figures(page: Page) -> None:
    text = page.locator("main").inner_text()
    assert not MONEY_OR_YIELD.search(text), MONEY_OR_YIELD.search(text)


def test_homeowner_journey_reaches_the_account_manager(
    page: Page, app_url: str, app_database_url: str
) -> None:
    name = f"Erika Journey {uuid4().hex[:6]}"  # fictional, unique per run
    email = f"{uuid4().hex[:8]}@example.com"

    # AC1: suggestions while typing, and picking one.
    address = page.get_by_role("combobox", name="Your address")
    address.press_sequentially("Musterstr")
    suggestion = page.get_by_role("option").first
    suggestion.wait_for()
    suggestion.click()  # fills the field
    page.get_by_role("button", name="Find my roof").click()

    # AC3: the building's roof faces, pre-filled from the Solar API.
    for face in ("face 1 (S 35°)", "face 2 (N 35°)"):  # in the suggestion's table
        expect(
            page.get_by_role("switch", name=f"Include suggested roof, {face}")
        ).to_be_checked()
    click_until(
        page,
        page.get_by_role("button", name="Add to your roofs"),
        shows=page.get_by_text("Your roofs (1)"),
    )
    _homeowner_text_is_free_of_money_figures(page)

    # AC5: correcting a pre-filled value.
    click_until(
        page,
        page.get_by_role("button", name="Edit roof 1, face 2 (N 35°)"),
        shows=page.get_by_role("dialog"),
    )
    dialog = page.get_by_role("dialog")
    dialog.get_by_role("spinbutton", name="Pitch (°)").fill("40")
    dialog.get_by_role("button", name="Save").click()
    expect(
        page.get_by_role("button", name="Edit roof 1, face 2 (N 40°)")
    ).to_be_visible()

    # AC8: energy use, including the numbers from the bill.
    click_until(
        page,
        page.get_by_role("button", name="Continue to energy use"),
        shows=page.get_by_text("Your energy use today"),
    )
    page.get_by_text("Your energy use today").wait_for()
    _homeowner_text_is_free_of_money_figures(page)
    people = page.get_by_role("spinbutton", name="People in your household")
    people.fill("3")
    people.press("Enter")
    page.get_by_role("button", name="Gas").click()
    page.get_by_role(
        "radiogroup", name="Planning to switch to a heat pump?"
    ).get_by_text("Maybe", exact=True).click()
    page.get_by_role("radiogroup", name="Do you have an electric car?").get_by_text(
        "No", exact=True
    ).click()
    page.get_by_role("radiogroup", name="Interested in a home battery?").get_by_text(
        "Yes", exact=True
    ).click()
    page.get_by_role("spinbutton", name="Annual electricity use (kWh)").fill("3500")
    page.get_by_role("spinbutton", name="Price per kWh (ct)").fill("35")
    page.get_by_role("spinbutton", name="Price per kWh (ct)").press("Enter")
    _idle(page)
    page.get_by_role("button", name="Continue", exact=True).click()

    # AC9: name, valid email and consent, then send.
    page.get_by_text("How can we reach you?").wait_for()
    _homeowner_text_is_free_of_money_figures(page)
    page.get_by_role("textbox", name="Your name").fill(name)
    page.get_by_role("textbox", name="Email address").fill(email)
    page.get_by_text("I agree that RoofSense stores").click()
    click_until(
        page,
        page.get_by_role("button", name="Send my enquiry"),
        shows=page.get_by_text("your enquiry has been sent"),
    )
    _homeowner_text_is_free_of_money_figures(page)  # AC13

    # AC10 (and AC7): saved, with where each value came from.
    engine = connect(app_database_url)
    try:
        (saved_id,) = [e.id for e in list_submissions(engine) if e.name == name]
        saved = load_submission(engine, saved_id)
    finally:
        engine.dispose()  # the app keeps writing to this file
    assert saved.email == email
    south, north = saved.roofs[0].faces
    assert (south.source, north.source) == ("Google", "edited")
    assert (north.pitch_degrees, north.google_pitch_degrees) == (40, 35)
    assert saved.roofs[0].imagery_quality is not None
    assert (saved.energy.annual_kwh, saved.energy.price_ct_per_kwh) == (3500, 35)

    # AC11: the account manager's structured summary.
    page.goto(f"{app_url}/?view=manager")
    password = page.get_by_role("textbox", name="Password")
    password.fill(ADMIN_PASSWORD)
    password.press("Enter")
    search = page.get_by_placeholder("Search name, email, street or postcode")
    search.fill(name)
    search.press("Enter")
    expect(page.get_by_role("heading", name=name)).to_be_visible()
    expect(page.get_by_text("Musterstraße 1").first).to_be_visible()
    expect(page.get_by_text("edited (Google: N 35°").first).to_be_visible()
    click_until(
        page,
        page.get_by_role("tab", name="Energy use"),
        shows=page.get_by_text("3,500 kWh").first,
    )
    expect(page.get_by_text("35 ct/kWh")).to_be_visible()


def test_address_outside_germany_is_not_supported(page: Page) -> None:
    """AC2: a clear message, and the flow doesn't continue."""
    address = page.get_by_role("combobox", name="Your address")
    address.press_sequentially("Mustergasse 1, 1010 Wien")
    address.press("Escape")  # close the suggestions
    page.get_by_role("button", name="Find my roof").click()
    _idle(page)

    expect(page.get_by_text("supports addresses in Germany only")).to_be_visible()
    expect(page.get_by_text("Select roofs that belong to you")).to_have_count(
        0
    )  # no roof step


def test_google_error_gives_a_plain_message_with_a_next_step(page: Page) -> None:
    """AC12: what happened and what to do, in plain words; no crash, no jargon."""
    address = page.get_by_role("combobox", name="Your address")
    address.press_sequentially("Störungsweg 1, 12345 Musterstadt")
    address.press("Escape")
    page.get_by_role("button", name="Find my roof").click()
    _idle(page)

    message = page.get_by_text("couldn't look up your address right now")
    expect(message).to_be_visible()
    expect(message).to_contain_text("try again later")
    expect(page.locator("main")).not_to_contain_text("HTTP 503")
    expect(page.get_by_text("Traceback")).to_have_count(0)
    expect(page.get_by_text("Select roofs that belong to you")).to_have_count(
        0
    )  # no roof step


def test_roof_lookup_error_gives_a_plain_message_with_a_next_step(page: Page) -> None:
    """AC12 for the Solar API: the address is found, the roof lookup fails."""
    address = page.get_by_role("combobox", name="Your address")
    address.press_sequentially("Dachstörung 1, 12345 Musterstadt")
    address.press("Escape")
    click_until(
        page,
        page.get_by_role("button", name="Find my roof"),
        shows=page.get_by_text("Select roofs that belong to you"),
    )
    _idle(page)

    message = page.get_by_text("couldn't look up the roof right now")
    expect(message).to_be_visible()
    expect(message).to_contain_text("try again later")
    expect(page.locator("main")).not_to_contain_text("HTTP 503")


def test_homeowners_see_no_developer_controls_and_little_empty_space(
    page: Page,
) -> None:
    # Streamlit's "Deploy" button and menu are for developers, not homeowners.
    expect(page.get_by_role("button", name="Deploy")).to_have_count(0)
    expect(page.get_by_role("button", name="Main menu")).to_have_count(0)
    # The title starts near the top, so each step's controls fit a laptop screen.
    title = box_of(page, page.get_by_role("heading", name="RoofSense"))
    assert title["y"] < 80, title


def test_address_step_says_what_happens_and_why_the_address_is_needed(
    page: Page,
) -> None:
    expect(page.get_by_text("Your address is used to find your roof")).to_be_visible()


def test_suggestions_and_enter_only_fill_the_field_the_button_looks_it_up(
    page: Page,
) -> None:
    address = page.get_by_role("combobox", name="Your address")  # label kept, hidden
    address.press_sequentially("Musterstr")
    page.get_by_role("option").first.click()
    _idle(page)

    # Picked, not submitted: the homeowner may still add a house number.
    expect(page.get_by_text("Select roofs that belong to you")).to_have_count(0)
    picked = address.input_value()
    assert picked.startswith("Musterstr")
    address.press("End")
    address.press_sequentially(" 1")
    address.press("Enter")
    _idle(page)
    expect(page.get_by_text("Select roofs that belong to you")).to_have_count(
        0
    )  # Enter: nothing

    click_until(
        page,
        page.get_by_role("button", name="Find my roof"),
        shows=page.get_by_text("Select roofs that belong to you"),
    )


def test_no_press_enter_hints_while_typing(page: Page) -> None:
    # Values are taken when leaving a field; Streamlit's hint is just noise.
    address = page.get_by_role("combobox", name="Your address")
    address.press_sequentially("Musterstr")
    page.get_by_role("option").first.wait_for()
    page.get_by_role("button", name="Find my roof").click()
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
    people = page.get_by_role("spinbutton", name="People in your household")
    people.fill("3")
    people.press("Tab")
    page.get_by_role("button", name="Gas").click()
    _idle(page)
    for group, answer in (
        ("Planning to switch to a heat pump?", "No"),
        ("Do you have an electric car?", "No"),
        ("Interested in a home battery?", "No"),
    ):
        page.get_by_role("radiogroup", name=group).get_by_text(
            answer, exact=True
        ).click()
        _idle(page)
    page.get_by_role("button", name="Continue", exact=True).click()
    name = page.get_by_role("textbox", name="Your name")
    name.press_sequentially("Erika")  # typing, not yet left the field

    expect(page.get_by_test_id("InputInstructions")).to_be_hidden()
