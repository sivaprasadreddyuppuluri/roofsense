"""Step 3: the homeowner's current energy use. Business rules only, no UI.

Everything here describes the household for the account manager. Nothing is
estimated: unknown consumption or price stays empty.
"""

from enum import StrEnum

from pydantic import BaseModel

HOUSEHOLD_SIZE_RANGE = (1, 100)
ANNUAL_KWH_RANGE = (500, 50_000)
PRICE_CT_RANGE = (10, 100)
CAR_KM_RANGE = (1_000, 100_000)


class Heating(StrEnum):
    GAS = "Gas"
    OIL = "Oil"
    HEAT_PUMP = "Heat pump"
    ELECTRIC = "Electric / night storage"
    DISTRICT = "District heating"
    WOOD = "Wood / pellets"
    OTHER = "Other"


class HeatPumpPlan(StrEnum):
    YES = "Yes"
    MAYBE = "Maybe"
    NO = "No"


class ElectricCar(StrEnum):
    HAVE = "I have one"
    PLANNING = "I'm planning one"
    NO = "No"


class BatteryInterest(StrEnum):
    YES = "Yes"
    NOT_SURE = "Not sure"
    NO = "No"


class EnergyProfile(BaseModel):
    household_size: int
    heating: list[Heating]  # at least one, in the order chosen
    heat_pump_plan: HeatPumpPlan | None  # None: already heats with a heat pump
    electric_car: ElectricCar
    car_km_per_year: int | None  # optional; None without an electric car
    battery_interest: BatteryInterest
    annual_kwh: float | None  # optional, from the homeowner's bill
    price_ct_per_kwh: float | None  # optional, from the homeowner's bill


class EnergyValidationError(ValueError):
    """The answers are incomplete or implausible. Messages are shown to the user.

    by_field maps each field (the make_energy_profile argument) to its message, so
    the form can show it next to the question; problems lists them all.
    """

    def __init__(self, by_field: dict[str, str]):
        super().__init__(" ".join(by_field.values()))
        self.by_field = by_field

    @property
    def problems(self) -> list[str]:
        return list(self.by_field.values())


def make_energy_profile(
    *,
    household_size: int | None,
    heating: list[Heating] | None,
    heat_pump_plan: HeatPumpPlan | None,
    electric_car: ElectricCar | None,
    car_km_per_year: int | None,
    battery_interest: BatteryInterest | None,
    annual_kwh: float | None,
    price_ct_per_kwh: float | None,
) -> EnergyProfile:
    """Check the homeowner's answers and drop answers to questions that don't apply.

    Raises EnergyValidationError listing every problem at once.
    """
    heating = list(dict.fromkeys(heating or []))  # drop repeats, keep order
    has_heat_pump = Heating.HEAT_PUMP in heating
    has_car = electric_car in (ElectricCar.HAVE, ElectricCar.PLANNING)
    heat_pump_plan = None if has_heat_pump else heat_pump_plan
    car_km_per_year = car_km_per_year if has_car else None

    problems: dict[str, str] = {}
    if household_size is None:
        problems["household_size"] = (
            "Please enter how many people live in your household."
        )
    elif not _within(household_size, HOUSEHOLD_SIZE_RANGE):
        problems["household_size"] = "Household size must be between 1 and 100 people."
    if not heating:
        problems["heating"] = "Please choose how your home is heated."
    if heating and not has_heat_pump and heat_pump_plan is None:
        problems["heat_pump_plan"] = "Please tell us whether you plan a heat pump."
    if electric_car is None:
        problems["electric_car"] = "Please tell us whether you have an electric car."
    if car_km_per_year is not None and not _within(car_km_per_year, CAR_KM_RANGE):
        problems["car_km_per_year"] = (
            "Distance per year is usually between 1,000 and 100,000 km."
        )
    if battery_interest is None:
        problems["battery_interest"] = (
            "Please tell us whether you're interested in a battery."
        )
    if annual_kwh is not None and not _within(annual_kwh, ANNUAL_KWH_RANGE):
        problems["annual_kwh"] = (
            "Annual electricity use is usually between 500 and 50,000 kWh. "
            "Please check the number on your bill."
        )
    if price_ct_per_kwh is not None:
        if price_ct_per_kwh < 1:  # typed in euros, e.g. 0.35
            problems["price_ct_per_kwh"] = (
                "Please enter the price in cents, e.g. 35 for 0.35 €/kWh."
            )
        elif not _within(price_ct_per_kwh, PRICE_CT_RANGE):
            problems["price_ct_per_kwh"] = (
                "Price per kWh is usually between 10 and 100 ct. "
                "Please check the number on your bill."
            )
    if problems:
        raise EnergyValidationError(problems)
    # Guaranteed by the checks above; tells the type checker. (EnergyProfile
    # would reject None too, so this is not the only safeguard.)
    assert household_size is not None
    assert electric_car is not None
    assert battery_interest is not None

    return EnergyProfile(
        household_size=household_size,
        heating=heating,
        heat_pump_plan=heat_pump_plan,
        electric_car=electric_car,
        car_km_per_year=car_km_per_year,
        battery_interest=battery_interest,
        annual_kwh=annual_kwh,
        price_ct_per_kwh=price_ct_per_kwh,
    )


def _within(value: float, bounds: tuple[float, float]) -> bool:
    low, high = bounds
    return low <= value <= high
