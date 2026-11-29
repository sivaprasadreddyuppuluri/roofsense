import pytest

from roofsense.energy import (
    BatteryInterest,
    ElectricCar,
    EnergyValidationError,
    Heating,
    HeatPumpPlan,
    make_energy_profile,
)


def answers(**changes) -> dict:
    """A complete, valid set of answers - tests change one thing at a time."""
    return {
        "household_size": 3,
        "heating": [Heating.GAS],
        "heat_pump_plan": HeatPumpPlan.MAYBE,
        "electric_car": ElectricCar.PLANNING,
        "car_km_per_year": 12_000,
        "battery_interest": BatteryInterest.YES,
        "annual_kwh": 3_800,
        "price_ct_per_kwh": 34.5,
    } | changes


def problems_for(**changes) -> list[str]:
    with pytest.raises(EnergyValidationError) as error:
        make_energy_profile(**answers(**changes))
    return error.value.problems


# --- Valid answers -------------------------------------------------------------------


def test_complete_answers_make_a_profile():
    profile = make_energy_profile(**answers())

    assert profile.household_size == 3
    assert profile.heating == [Heating.GAS]
    assert profile.heat_pump_plan == HeatPumpPlan.MAYBE
    assert profile.car_km_per_year == 12_000
    assert profile.price_ct_per_kwh == 34.5


def test_consumption_and_price_are_optional():
    profile = make_energy_profile(
        **answers(annual_kwh=None, price_ct_per_kwh=None, car_km_per_year=None)
    )

    assert profile.annual_kwh is None
    assert profile.price_ct_per_kwh is None
    assert profile.car_km_per_year is None


def test_heat_pump_plan_is_not_asked_when_already_heating_with_one():
    profile = make_energy_profile(
        **answers(heating=[Heating.HEAT_PUMP], heat_pump_plan=None)
    )

    assert profile.heat_pump_plan is None


def test_heat_pump_plan_is_dropped_when_already_heating_with_one():
    """A leftover answer from before the heating was changed must not be stored."""
    profile = make_energy_profile(
        **answers(heating=[Heating.HEAT_PUMP], heat_pump_plan=HeatPumpPlan.YES)
    )

    assert profile.heat_pump_plan is None


# --- Several heating sources --------------------------------------------------------


def test_several_heating_sources():
    profile = make_energy_profile(**answers(heating=[Heating.GAS, Heating.WOOD]))

    assert profile.heating == [Heating.GAS, Heating.WOOD]


def test_repeated_heating_source_is_kept_once():
    profile = make_energy_profile(**answers(heating=[Heating.GAS, Heating.GAS]))

    assert profile.heating == [Heating.GAS]


def test_heat_pump_among_several_sources_skips_the_heat_pump_question():
    profile = make_energy_profile(
        **answers(
            heating=[Heating.GAS, Heating.HEAT_PUMP], heat_pump_plan=HeatPumpPlan.YES
        )
    )

    assert profile.heat_pump_plan is None


def test_no_heating_source_chosen():
    assert problems_for(heating=[]) == ["Please choose how your home is heated."]


def test_car_distance_is_dropped_without_an_electric_car():
    profile = make_energy_profile(
        **answers(electric_car=ElectricCar.NO, car_km_per_year=15_000)
    )

    assert profile.car_km_per_year is None


# --- Missing required answers --------------------------------------------------------


@pytest.mark.parametrize(
    ("field", "message"),
    [
        ("household_size", "Please enter how many people live in your household."),
        ("heating", "Please choose how your home is heated."),
        ("heat_pump_plan", "Please tell us whether you plan a heat pump."),
        ("electric_car", "Please tell us whether you have an electric car."),
        ("battery_interest", "Please tell us whether you're interested in a battery."),
    ],
)
def test_missing_required_answer_is_explained(field, message):
    assert problems_for(**{field: None}) == [message]


def test_each_problem_names_its_field_so_it_can_be_shown_next_to_it():
    with pytest.raises(EnergyValidationError) as error:
        make_energy_profile(
            **answers(household_size=None, battery_interest=None, annual_kwh=10)
        )

    assert list(error.value.by_field) == [
        "household_size",
        "battery_interest",
        "annual_kwh",
    ]
    assert error.value.by_field["household_size"] == (
        "Please enter how many people live in your household."
    )


def test_all_problems_are_reported_at_once():
    problems = problems_for(household_size=None, heating=None, battery_interest=None)

    assert len(problems) == 3


# --- Implausible numbers -------------------------------------------------------------

KWH_MESSAGE = (
    "Annual electricity use is usually between 500 and 50,000 kWh. "
    "Please check the number on your bill."
)
PRICE_MESSAGE = (
    "Price per kWh is usually between 10 and 100 ct. "
    "Please check the number on your bill."
)


@pytest.mark.parametrize("size", [0, 101])
def test_household_size_must_be_plausible(size):
    assert problems_for(household_size=size) == [
        "Household size must be between 1 and 100 people."
    ]


@pytest.mark.parametrize("size", [21, 100])
def test_large_households_are_fine(size):
    make_energy_profile(**answers(household_size=size))  # no problem raised


@pytest.mark.parametrize("kwh", [100, 60_000])
def test_annual_consumption_must_be_plausible(kwh):
    assert problems_for(annual_kwh=kwh) == [KWH_MESSAGE]


def test_price_in_euros_gets_a_hint_to_use_cents():
    assert problems_for(price_ct_per_kwh=0.35) == [
        "Please enter the price in cents, e.g. 35 for 0.35 €/kWh."
    ]


@pytest.mark.parametrize("price", [3, 150])
def test_price_must_be_plausible(price):
    assert problems_for(price_ct_per_kwh=price) == [PRICE_MESSAGE]


@pytest.mark.parametrize("km", [50, 200_000])
def test_car_distance_must_be_plausible(km):
    assert problems_for(car_km_per_year=km) == [
        "Distance per year is usually between 1,000 and 100,000 km."
    ]
