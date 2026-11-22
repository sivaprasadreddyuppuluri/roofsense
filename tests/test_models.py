import pytest
from pydantic import ValidationError

from roofsense.models import RoofFace, SelectedRoof


def test_selected_roof_needs_a_google_building_or_a_drawn_id():
    # Every roof needs an id: the map, the edits and the database refer to it.
    with pytest.raises(ValidationError, match="building or a drawn id"):
        SelectedRoof(faces=[RoofFace(area_m2=20)])


def test_drawn_roof_uses_its_drawn_id():
    roof = SelectedRoof(faces=[RoofFace(area_m2=20)], drawn_id="drawn/1")

    assert roof.id == "drawn/1"
