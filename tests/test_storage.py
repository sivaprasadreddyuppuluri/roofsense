from datetime import UTC, date, datetime

import pytest
from sqlalchemy import func, select

from roofsense.contact import make_contact
from roofsense.energy import (
    BatteryInterest,
    ElectricCar,
    Heating,
    HeatPumpPlan,
    make_energy_profile,
)
from roofsense.models import BuildingInsights, GeocodedAddress, LatLng, RoofSegment
from roofsense.outline import RoofType, add_drawn_roof, drawn_faces
from roofsense.roofs import edit_face, select_roof
from roofsense.storage import (
    DuplicateEmailError,
    EnquiryStatus,
    StorageError,
    Submission,
    connect,
    delete_enquiry,
    faces,
    latest_submission_id,
    list_submissions,
    load_submission,
    roofs,
    save_submission,
    submissions,
    update_enquiry,
)

NOW = datetime(2026, 5, 4, 9, 30, tzinfo=UTC)
# Fictional address and building.
ADDRESS = GeocodedAddress(
    formatted_address="Musterstraße 1, 12345 Musterstadt, Germany",
    country_code="DE",
    latitude=52.1,
    longitude=13.2,
    location_type="ROOFTOP",
)
HOUSE = BuildingInsights(
    id="buildings/fictional-house",
    center=LatLng(latitude=52.1, longitude=13.2),
    bounding_box=None,
    imagery_quality="HIGH",
    imagery_date=date(2024, 6, 1),
    whole_roof_area_m2=80,
    segments=[
        RoofSegment(
            pitch_degrees=35,
            azimuth_degrees=180,
            area_m2=40,
            center=LatLng(latitude=52.10001, longitude=13.20001),
        ),
        RoofSegment(pitch_degrees=35, azimuth_degrees=0, area_m2=40),
    ],
)
GARAGE_OUTLINE = [
    LatLng(latitude=52.1002, longitude=13.2),
    LatLng(latitude=52.1002, longitude=13.20008),
    LatLng(latitude=52.10025, longitude=13.20008),
    LatLng(latitude=52.10025, longitude=13.2),
]


def submission(email: str = "kim@example.com") -> Submission:
    house = select_roof(HOUSE)
    house = edit_face(house, 1, pitch=30, azimuth=0, area=38)  # homeowner corrected it
    roofs = add_drawn_roof(
        [house], GARAGE_OUTLINE, drawn_faces(GARAGE_OUTLINE, RoofType.FLAT, 0, None)
    )
    return Submission(
        address=ADDRESS,
        roofs=roofs,
        energy=make_energy_profile(
            household_size=3,
            heating=[Heating.GAS, Heating.WOOD],
            heat_pump_plan=HeatPumpPlan.MAYBE,
            electric_car=ElectricCar.PLANNING,
            car_km_per_year=None,
            battery_interest=BatteryInterest.YES,
            annual_kwh=3500,
            price_ct_per_kwh=None,
        ),
        contact=make_contact(name="Kim Muster", email=email, consent=True),
    )


@pytest.fixture
def engine(tmp_path):
    return connect(f"sqlite:///{tmp_path / 'db' / 'test.db'}")  # folder is created


def test_saved_submission_reads_back_for_the_account_manager(engine):
    sub = submission()

    submission_id = save_submission(engine, sub, now=NOW)
    saved = load_submission(engine, submission_id)

    assert saved.id == submission_id
    assert saved.created_at == NOW
    assert saved.name == "Kim Muster"
    assert saved.email == "kim@example.com"
    assert saved.consent_text == sub.contact.consent_text
    assert saved.address == ADDRESS.formatted_address
    assert (saved.latitude, saved.longitude) == (52.1, 13.2)
    assert saved.energy == sub.energy

    house, garage = saved.roofs
    assert house.number == 1
    assert house.google_building_id == "buildings/fictional-house"
    assert house.imagery_quality == "HIGH"
    assert house.imagery_date == date(2024, 6, 1)
    assert house.outline is None
    south, north = house.faces
    assert (south.pitch_degrees, south.azimuth_degrees, south.area_m2) == (35, 180, 40)
    assert south.source == "Google"
    assert (south.latitude, south.longitude) == (52.10001, 13.20001)
    assert (north.pitch_degrees, north.area_m2, north.source) == (30, 38, "edited")
    assert (north.google_pitch_degrees, north.google_area_m2) == (35, 40)  # kept

    assert garage.number == 2
    assert garage.google_building_id is None
    assert garage.imagery_quality is None
    assert garage.outline == GARAGE_OUTLINE
    (flat,) = garage.faces
    assert flat.source == "drawn by you"
    assert flat.google_area_m2 is None


def test_latest_submission(engine):
    assert latest_submission_id(engine) is None
    save_submission(engine, submission("a@example.com"), now=NOW)
    second = save_submission(engine, submission("b@example.com"), now=NOW)

    assert latest_submission_id(engine) == second


def test_same_email_twice_is_refused_and_nothing_extra_is_saved(engine):
    first = save_submission(engine, submission("kim@example.com"), now=NOW)

    with pytest.raises(DuplicateEmailError):
        save_submission(engine, submission(" KIM@example.com"), now=NOW)

    assert latest_submission_id(engine) == first


def test_unknown_submission_id(engine):
    with pytest.raises(LookupError):
        load_submission(engine, 999)


def test_unreachable_database_raises_a_storage_error(tmp_path):
    with pytest.raises(StorageError):
        engine = connect(f"sqlite:///{tmp_path}")  # a folder, not a database file
        save_submission(engine, submission(), now=NOW)


def test_submission_without_roof_faces_is_refused():
    sub = submission()

    with pytest.raises(ValueError):
        Submission(
            address=sub.address, roofs=[], energy=sub.energy, contact=sub.contact
        )


def test_enquiry_list_is_newest_first_with_roof_totals(engine):
    first = save_submission(engine, submission("a@example.com"), now=NOW)
    later = NOW.replace(hour=12)
    second = save_submission(engine, submission("b@example.com"), now=later)

    overview = list_submissions(engine)

    assert [s.id for s in overview] == [second, first]
    newest = overview[0]
    assert newest.created_at == later
    assert (newest.name, newest.email) == ("Kim Muster", "b@example.com")
    assert newest.address == ADDRESS.formatted_address
    assert newest.roof_count == 2
    assert newest.total_area_m2 == pytest.approx(108.4, abs=0.1)  # 40 + 38 + drawn 30.4


def test_enquiry_list_is_empty_without_enquiries(engine):
    assert list_submissions(engine) == []


def test_new_enquiries_start_as_new_without_notes(engine):
    saved = load_submission(engine, save_submission(engine, submission(), now=NOW))

    assert saved.status == EnquiryStatus.NEW
    assert saved.notes == ""
    assert list_submissions(engine)[0].status == EnquiryStatus.NEW


def test_account_manager_updates_status_and_notes(engine):
    enquiry_id = save_submission(engine, submission(), now=NOW)

    update_enquiry(engine, enquiry_id, status=EnquiryStatus.CONTACTED)
    update_enquiry(
        engine, enquiry_id, notes="Called, wants a quote for the garage too."
    )

    saved = load_submission(engine, enquiry_id)
    assert saved.status == EnquiryStatus.CONTACTED  # not reset by the notes update
    assert saved.notes == "Called, wants a quote for the garage too."


def test_updating_an_unknown_enquiry(engine):
    with pytest.raises(LookupError):
        update_enquiry(engine, 999, status=EnquiryStatus.WON)


# --- Deleting (AC15) -----------------------------------------------------------------


def _count(engine, table) -> int:
    with engine.connect() as conn:
        return conn.execute(select(func.count()).select_from(table)).scalar_one()


def test_deleting_an_enquiry_removes_it_with_its_roofs_and_faces(engine):
    kept = save_submission(engine, submission("keep@example.com"), now=NOW)
    gone = save_submission(engine, submission("gone@example.com"), now=NOW)

    delete_enquiry(engine, gone)

    assert [e.id for e in list_submissions(engine)] == [kept]
    with pytest.raises(LookupError):
        load_submission(engine, gone)
    # Only the kept enquiry's 2 roofs and 3 faces remain.
    assert (
        _count(engine, submissions),
        _count(engine, roofs),
        _count(engine, faces),
    ) == (
        1,
        2,
        3,
    )


def test_email_can_be_used_again_after_deleting(engine):
    first = save_submission(engine, submission(), now=NOW)
    delete_enquiry(engine, first)

    again = save_submission(engine, submission(), now=NOW)

    assert load_submission(engine, again).email == "kim@example.com"


def test_ids_are_never_reused_after_deleting(engine):
    # The admin view keys widget state (notes, status) by id: a reused id would
    # show a deleted enquiry's unsaved notes on the next one.
    first = save_submission(engine, submission(), now=NOW)
    delete_enquiry(engine, first)

    assert save_submission(engine, submission(), now=NOW) != first


def test_deleting_an_unknown_enquiry(engine):
    with pytest.raises(LookupError):
        delete_enquiry(engine, 999)
