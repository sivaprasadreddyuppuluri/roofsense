"""AC15: an account manager deletes an enquiry after confirming which one."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from e2e_helpers import (
    ADMIN_PASSWORD,
    STREAMLIT_IDLE,
    block_outside,
    box_of,
    click_until,
)
from playwright.sync_api import expect, sync_playwright

from roofsense.contact import make_contact
from roofsense.energy import (
    BatteryInterest,
    ElectricCar,
    Heating,
    HeatPumpPlan,
    make_energy_profile,
)
from roofsense.models import GeocodedAddress
from roofsense.outline import add_roof_by_hand
from roofsense.roofs import add_face
from roofsense.storage import (
    Submission,
    connect,
    delete_enquiry,
    list_submissions,
    save_submission,
)


def _seed(database_url: str, name: str) -> int:
    roof = add_face(add_roof_by_hand([])[0], pitch=30, azimuth=180, area=40)
    return save_submission(
        connect(database_url),
        Submission(
            address=GeocodedAddress(
                formatted_address="Löschweg 9, 12345 Musterstadt, Germany",
                country_code="DE",
                latitude=52.0,
                longitude=13.0,
                location_type="ROOFTOP",
            ),
            roofs=[roof],
            energy=make_energy_profile(
                household_size=2,
                heating=[Heating.GAS],
                heat_pump_plan=HeatPumpPlan.NO,
                electric_car=ElectricCar.NO,
                car_km_per_year=None,
                battery_interest=BatteryInterest.NO,
                annual_kwh=None,
                price_ct_per_kwh=None,
            ),
            contact=make_contact(
                name=name, email=f"{uuid4().hex[:8]}@example.com", consent=True
            ),
        ),
        now=datetime.now(UTC),
    )


@pytest.fixture
def admin(app_url: str, app_database_url: str):
    """The admin interface, logged in, with a fresh fictional enquiry selected."""
    name = f"Dora Delete {uuid4().hex[:6]}"  # fictional, unique per test
    enquiry_id = _seed(app_database_url, name)
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        block_outside(page, app_url)
        page.goto(app_url)
        page.goto(f"{app_url}/?view=manager")
        password = page.get_by_role("textbox", name="Password")
        password.fill(ADMIN_PASSWORD)
        password.press("Enter")
        search = page.get_by_placeholder("Search name, email, street or postcode")
        search.fill(name)
        search.press("Enter")
        page.get_by_role("heading", name=name).wait_for()
        page.wait_for_function(STREAMLIT_IDLE)
        yield page, enquiry_id, name
        browser.close()


def _ids(database_url: str) -> list[int]:
    return [e.id for e in list_submissions(connect(database_url))]


def test_delete_asks_first_naming_the_enquiry(admin, app_database_url: str) -> None:
    page, enquiry_id, name = admin
    click_until(
        page,
        page.get_by_role("button", name="Delete enquiry"),
        shows=page.get_by_role("dialog"),
    )
    dialog = page.get_by_role("dialog")
    expect(dialog).to_contain_text(f"Delete the enquiry from {name}")
    expect(dialog).to_contain_text("Löschweg 9")
    expect(dialog).to_contain_text("can't be undone")

    dialog.get_by_role("button", name="Cancel").click()
    expect(dialog).to_be_hidden()
    assert enquiry_id in _ids(app_database_url)


def test_confirmed_delete_removes_the_enquiry(admin, app_database_url: str) -> None:
    page, enquiry_id, name = admin
    click_until(
        page,
        page.get_by_role("button", name="Delete enquiry"),
        shows=page.get_by_role("dialog"),
    )
    page.get_by_role("dialog").get_by_role("button", name="Delete", exact=True).click()
    page.wait_for_function(STREAMLIT_IDLE)

    expect(page.get_by_role("heading", name=name)).to_have_count(0)
    expect(page.get_by_text(f"Enquiry from {name} deleted")).to_be_visible()
    assert enquiry_id not in _ids(app_database_url)


def test_after_a_delete_no_other_enquiry_is_selected_by_itself(
    app_url: str, app_database_url: str
) -> None:
    # Deleting the selected row must not leave the next homeowner's enquiry
    # selected in its place, where a second click would delete it too.
    group = f"Grete {uuid4().hex[:6]}"  # fictional, unique to this test
    for n in (1, 2, 3):
        _seed(app_database_url, f"{group} {n}")  # newest first: 3, 2, 1
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        block_outside(page, app_url)
        page.goto(app_url)
        page.goto(f"{app_url}/?view=manager")
        password = page.get_by_role("textbox", name="Password")
        password.fill(ADMIN_PASSWORD)
        password.press("Enter")
        search = page.get_by_placeholder("Search name, email, street or postcode")
        search.fill(group)
        search.press("Enter")
        page.get_by_role("heading", name=f"{group} 3").wait_for()
        # Select the middle row (the list is drawn on a canvas: click its checkbox).
        grid = page.locator('[class*="st-key-enquiry_list"] canvas').first
        box = box_of(page, grid)
        page.mouse.click(box["x"] + 16, box["y"] + 35 * 2.5)
        page.get_by_role("heading", name=f"{group} 2").wait_for()

        click_until(
            page,
            page.get_by_role("button", name="Delete enquiry"),
            shows=page.get_by_role("dialog"),
        )
        page.get_by_role("dialog").get_by_role(
            "button", name="Delete", exact=True
        ).click()
        page.get_by_text(f"Enquiry from {group} 2 deleted").wait_for()
        page.wait_for_function(STREAMLIT_IDLE)

        # Back to the list's default (the newest), not row 2 = "group 1".
        expect(page.get_by_role("heading", name=f"{group} 3")).to_be_visible()
        expect(page.get_by_role("heading", name=f"{group} 1")).to_have_count(0)
        browser.close()


def test_enquiry_deleted_elsewhere_gives_a_message_not_a_crash(
    admin, app_database_url: str
) -> None:
    page, enquiry_id, _ = admin
    # Leaving the search box can rerun the page; let that happen first, so the
    # status change below is what meets the deleted enquiry.
    page.get_by_role("heading", name="RoofSense").click()
    page.wait_for_function(STREAMLIT_IDLE)
    delete_enquiry(connect(app_database_url), enquiry_id)  # e.g. in another tab

    page.get_by_role("combobox", name="Status").click()
    page.get_by_role("option", name="Contacted").click()
    page.wait_for_function(STREAMLIT_IDLE)

    expect(page.get_by_text("This enquiry was deleted")).to_be_visible()
    expect(page.get_by_text("Traceback")).to_have_count(0)


def test_status_change_is_confirmed_inline_not_by_a_toast(admin) -> None:
    page, _, _ = admin
    page.get_by_role("heading", name="RoofSense").click()  # leave the search box
    page.wait_for_function(STREAMLIT_IDLE)
    page.get_by_role("combobox", name="Status").click()
    page.get_by_role("option", name="Contacted").click()
    page.wait_for_function(STREAMLIT_IDLE)

    status = page.get_by_role("status").filter(has_text="Status set to Contacted")
    expect(status).to_be_visible()
    expect(page.locator('[data-testid="stToast"]')).to_have_count(0)


def test_homeowners_see_no_link_to_the_admin_area(app_url: str) -> None:
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        block_outside(page, app_url)
        page.goto(app_url)
        page.get_by_role("button", name="Find my roof").wait_for()
        expect(page.get_by_role("button", name="Account manager")).to_have_count(0)

        page.goto(f"{app_url}/?view=manager")  # the admin area is still there
        expect(page.get_by_role("textbox", name="Password")).to_be_visible()
        click_until(
            page,
            page.get_by_role("button", name="Homeowner form"),
            shows=page.get_by_role("button", name="Find my roof"),
        )
        browser.close()


def test_a_name_with_a_link_in_it_shows_as_plain_text(
    app_url: str, app_database_url: str
) -> None:
    name = f"Mallory [Click here](https://bad.example) {uuid4().hex[:6]}"
    _seed(app_database_url, name)
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        block_outside(page, app_url)
        page.goto(f"{app_url}/?view=manager")
        password = page.get_by_role("textbox", name="Password")
        password.fill(ADMIN_PASSWORD)
        password.press("Enter")
        search = page.get_by_placeholder("Search name, email, street or postcode")
        search.fill(name.split()[-1])
        search.press("Enter")
        page.get_by_role("heading", name="Mallory").wait_for()
        expect(page.get_by_role("link", name="Click here")).to_have_count(0)
        expect(page.get_by_role("heading", name="Mallory")).to_contain_text(
            "[Click here]"
        )
        browser.close()
