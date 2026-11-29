from datetime import UTC, datetime

import pytest
from test_storage import NOW, submission

from roofsense.energy import (
    BatteryInterest,
    ElectricCar,
    Heating,
    HeatPumpPlan,
    make_energy_profile,
)
from roofsense.manager import (
    QueueView,
    area_by_direction,
    delete_question,
    energy_rows,
    escape_markdown,
    face_rows,
    filter_enquiries,
    google_maps_url,
    mailto_url,
    notes_preview,
    password_matches,
    place_label,
    quality_notes,
    queue_counts,
    received_day,
    received_label,
    roof_title,
)
from roofsense.storage import (
    EnquiryStatus,
    SubmissionOverview,
    connect,
    load_submission,
    save_submission,
)


@pytest.fixture
def saved(tmp_path):
    engine = connect(f"sqlite:///{tmp_path / 'test.db'}")
    return load_submission(engine, save_submission(engine, submission(), now=NOW))


# --- Access --------------------------------------------------------------------


def test_correct_password_opens_the_enquiries():
    assert password_matches("password", expected="password")


@pytest.mark.parametrize("given", ["", "Password", "password ", "wrong"])
def test_wrong_password_is_refused(given):
    assert not password_matches(given, expected="password")


def test_nothing_opens_when_no_password_is_configured():
    assert not password_matches("", expected=None)
    assert not password_matches("anything", expected=None)


# --- Summary -------------------------------------------------------------------


def test_received_time_is_shown_in_german_time():
    summer = datetime(2026, 5, 4, 9, 30, tzinfo=UTC)  # CEST = UTC+2
    winter = datetime(2026, 1, 4, 9, 30, tzinfo=UTC)  # CET = UTC+1

    assert received_label(summer) == "4 May 2026, 11:30"
    assert received_label(winter) == "4 Jan 2026, 10:30"


def test_roof_titles_say_where_the_roof_came_from(saved):
    house, garage = saved.roofs

    assert roof_title(house) == "Roof 1 · from Google · imagery HIGH, Jun 2024 · 78 m²"
    assert roof_title(garage) == "Roof 2 · drawn by the homeowner · 30 m²"


def test_roof_entered_without_the_map_says_so(saved):
    entered = saved.roofs[1].model_copy(update={"outline": None})

    assert roof_title(entered) == "Roof 2 · entered by the homeowner · 30 m²"


def test_face_rows_show_corrections_next_to_googles_values(saved):
    south, north = face_rows(saved.roofs[0])

    assert south == {
        "Direction": "S 35°",
        "Area": "40 m²",
        "Source": "Google",
    }
    assert north == {
        "Direction": "N 30°",
        "Area": "38 m²",
        "Source": "edited (Google: N 35°, 40 m²)",
    }


def test_drawn_face_says_so(saved):
    (flat,) = face_rows(saved.roofs[1])

    assert flat == {
        "Direction": "flat",
        "Area": "30 m²",
        "Source": "drawn by homeowner",
    }


def test_roof_area_by_direction_groups_south_east_west_north_flat(saved):
    # house: S 40, N 38 (edited); garage: flat 30.4
    assert area_by_direction(saved.roofs) == [
        ("South", 40),
        ("North", 38),
        ("Flat", pytest.approx(30.4, abs=0.1)),
    ]


def test_quality_notes_point_out_what_to_double_check(saved):
    assert quality_notes(saved) == [
        "1 roof drawn by the homeowner",
        "1 value changed by the homeowner",
    ]


def test_quality_notes_tell_roofs_entered_without_the_map_apart(saved):
    house, garage = saved.roofs
    entered = garage.model_copy(update={"outline": None, "number": 3})
    enquiry = saved.model_copy(update={"roofs": [house, garage, entered]})

    assert quality_notes(enquiry)[:2] == [
        "1 roof drawn by the homeowner",
        "1 roof entered by the homeowner without the map",
    ]


def test_quality_notes_for_approximate_location_and_older_imagery(saved):
    house = saved.roofs[0].model_copy(update={"imagery_quality": "MEDIUM"})
    enquiry = saved.model_copy(
        update={"location_type": "APPROXIMATE", "roofs": [house]}
    )

    assert quality_notes(enquiry) == [
        "Address located only approximately - check the roofs",
        "Roof 1: Google imagery quality MEDIUM",
        "1 value changed by the homeowner",
    ]


def test_energy_rows_for_several_heating_sources(saved):
    rows = dict(energy_rows(saved.energy))

    assert rows == {
        "People in household": "3",
        "Heating": "Gas, Wood / pellets",
        "Heat pump planned": "Maybe",
        "Electric car": "I'm planning one",
        "Home battery interest": "Yes",
        "Annual electricity use": "3,500 kWh",
        "Electricity price": "not given",
    }


def test_energy_rows_for_a_single_source_heat_pump_and_car_distance():
    energy = make_energy_profile(
        household_size=1,
        heating=[Heating.HEAT_PUMP],
        heat_pump_plan=HeatPumpPlan.NO,
        electric_car=ElectricCar.HAVE,
        car_km_per_year=12_000,
        battery_interest=BatteryInterest.NOT_SURE,
        annual_kwh=None,
        price_ct_per_kwh=34.5,
    )

    rows = dict(energy_rows(energy))

    assert rows["Heating"] == "Heat pump"
    assert rows["Heat pump planned"] == "already has one"
    assert rows["Electric car"] == "I have one · 12,000 km/year"
    assert rows["Annual electricity use"] == "not given"
    assert rows["Electricity price"] == "34.5 ct/kWh"


def test_google_maps_link_for_the_address():
    assert google_maps_url(52.1, 13.2) == (
        "https://www.google.com/maps/search/?api=1&query=52.1%2C13.2"
    )


# --- Work queue ----------------------------------------------------------------


def overview(
    id: int,
    status: EnquiryStatus,
    name="Kim Muster",
    address="Musterstraße 1, 12345 Musterstadt",
):
    return SubmissionOverview(
        id=id,
        created_at=NOW,
        name=name,
        email=f"{name.split()[0].lower()}@example.com",
        address=address,
        roof_count=1,
        total_area_m2=50,
        status=status,
    )


QUEUE = [
    overview(1, EnquiryStatus.NEW, "Kim Muster"),
    overview(
        2, EnquiryStatus.CONTACTED, "Alex Beispiel", "Weg 2, 54321 Beispielhausen"
    ),
    overview(3, EnquiryStatus.QUOTE_SENT, "Sam Probe"),
    overview(4, EnquiryStatus.WON, "Jo Test"),
    overview(5, EnquiryStatus.LOST, "Ira Fiktiv"),
]


def test_open_enquiries_are_those_not_yet_won_or_lost():
    assert [s.id for s in filter_enquiries(QUEUE, QueueView.OPEN, "")] == [1, 2, 3]


def test_queue_counts_for_the_filter():
    assert queue_counts(QUEUE) == {
        QueueView.OPEN: 3,
        QueueView.WON: 1,
        QueueView.LOST: 1,
        QueueView.ALL: 5,
    }


@pytest.mark.parametrize(
    ("search", "ids"),
    [
        ("alex", [2]),  # name, any case
        ("54321", [2]),  # postcode
        ("beispielhausen", [2]),  # town
        ("sam@example", [3]),  # email
        ("  kim  ", [1]),  # spaces ignored
        ("nobody", []),
    ],
)
def test_search_by_name_email_or_address(search, ids):
    assert [s.id for s in filter_enquiries(QUEUE, QueueView.ALL, search)] == ids


@pytest.mark.parametrize(
    ("address", "place"),
    [
        ("Musterweg 1, 12345 Musterstadt, Germany", "12345 Musterstadt"),
        (
            "Musterweg, 12345 Musterstadt-Bezirk Nord, Germany",
            "12345 Musterstadt-Bezirk Nord",
        ),
        ("12345 Musterstadt, Germany", "12345 Musterstadt"),
        ("Musterstadt", "Musterstadt"),
    ],
)
def test_place_for_the_list_is_postcode_and_town(address, place):
    assert place_label(address) == place


def test_list_shows_the_day_only_in_german_time():
    late_evening = datetime(2026, 5, 4, 22, 30, tzinfo=UTC)  # already 5 May in Berlin

    assert received_day(late_evening) == "5 May"


# --- Notes preview ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("notes", "preview", "more"),
    [
        ("", [], False),
        ("   \n  ", [], False),
        ("Called, no answer.", ["Called, no answer."], False),
        ("Line 1\nLine 2", ["Line 1", "Line 2"], False),
        ("Line 1\nLine 2\nLine 3", ["Line 1", "Line 2"], True),
        ("Line 1\n\n\nLine 2", ["Line 1", "Line 2"], False),  # blank lines skipped
    ],
)
def test_notes_preview_shows_the_first_two_lines(notes, preview, more):
    assert notes_preview(notes) == (preview, more)


def test_a_very_long_line_is_shortened_too():
    lines, more = notes_preview("x" * 300)

    assert lines == ["x" * 160 + "…"]
    assert more


def test_a_note_ending_with_an_ellipsis_is_not_mistaken_for_more():
    assert notes_preview("Will call back…") == (["Will call back…"], False)


# --- Deleting (AC15) -----------------------------------------------------------------


def test_delete_question_names_the_enquiry_and_says_it_is_final(saved):
    question = delete_question(saved)

    assert question == (
        "Delete the enquiry from Kim Muster "
        "(Musterstraße 1, 12345 Musterstadt, Germany)? "
        "Its roofs, energy use and notes are deleted too. This can't be undone."
    )


# --- Homeowner input shown to the account manager ------------------------------------


def test_names_cannot_turn_into_links_or_formatting():
    shown = escape_markdown("Kim [Click here](https://bad.example) *now*")

    assert "[" not in shown.replace("\\[", "")  # every bracket is escaped
    assert shown == r"Kim \[Click here\]\(https://bad\.example\) \*now\*"


def test_ordinary_names_are_unchanged():
    assert escape_markdown("Kim Muster") == "Kim Muster"


def test_mailto_link_cannot_add_recipients_or_text():
    url = mailto_url("a@b.de?cc=x@y.de&body=Hi")

    assert url == "mailto:a@b.de%3Fcc%3Dx@y.de%26body%3DHi"
    assert "?" not in url and "&" not in url


def test_mailto_link_for_a_normal_address():
    assert mailto_url("kim@example.com") == "mailto:kim@example.com"
