import pytest
from decimal import Decimal
from io import StringIO
from unittest.mock import patch, mock_open
from django.core.management import call_command
from apps.fuel.models import FuelStation


@pytest.mark.django_db
def test_import_fuel_prices_command():
    csv_content = (
        "OPIS Truckstop ID,Truckstop Name,Address,City,State,Rack ID,Retail Price\n"
        "100,Test Stop A,123 Main St,Miami,FL,10,3.50\n"
        "100,Test Stop A Dup,123 Main St,Miami,FL,10,3.20\n"  # Duplicate OPIS ID, lower price -> should update
        "200,Test Stop B,456 Oak Rd,Dallas,TX,20,3.60\n"
    )

    # We mock open inside the specific command module to avoid intercepting Python's internal open calls (like gettext)
    with patch(
        "apps.fuel.management.commands.import_fuel_prices.open",
        mock_open(read_data=csv_content),
    ):
        with patch("os.path.exists", return_value=True):
            call_command("import_fuel_prices", "mock_file.csv")

    # Check that duplicates were resolved to the lowest price
    assert FuelStation.objects.count() == 2

    station_a = FuelStation.objects.get(opis_id=100)
    assert station_a.retail_price == Decimal("3.20")
    assert station_a.name == "Test Stop A Dup"

    station_b = FuelStation.objects.get(opis_id=200)
    assert station_b.retail_price == Decimal("3.60")


@pytest.mark.django_db
def test_geocode_fuel_stations_mock():
    # Seed stations without coordinates
    FuelStation.objects.create(
        opis_id=1,
        rack_id=10,
        name="S1",
        address="A1",
        city="C1",
        state="TX",
        retail_price=3.50,
    )
    FuelStation.objects.create(
        opis_id=2,
        rack_id=10,
        name="S2",
        address="A2",
        city="C2",
        state="NY",
        retail_price=3.60,
    )

    assert FuelStation.objects.filter(latitude__isnull=True).count() == 2

    # Call geocode command with --mock flag
    call_command("geocode_fuel_stations", "--mock")

    # Coordinates should be populated
    assert FuelStation.objects.filter(latitude__isnull=True).count() == 0

    s1 = FuelStation.objects.get(opis_id=1)
    s2 = FuelStation.objects.get(opis_id=2)
    assert s1.latitude is not None
    assert s2.latitude is not None

    # Running it again should do nothing
    out = StringIO()
    call_command("geocode_fuel_stations", "--mock", stdout=out)
    assert "All stations already geocoded!" in out.getvalue()
