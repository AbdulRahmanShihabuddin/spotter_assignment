import pytest
from decimal import Decimal
from apps.fuel.models import FuelStation
from apps.optimization.services import RouteOptimizer, ImpossibleRouteError


def test_haversine_distance():
    # Distance between New York (40.7128, -74.0060) and Washington DC (38.9072, -77.0369)
    # is roughly 203-205 miles.
    dist = RouteOptimizer.haversine_distance(40.7128, -74.0060, 38.9072, -77.0369)
    assert 200 <= dist <= 210


def test_optimization_short_trip():
    # Route of 300 miles (starts at 40.0, -74.0 and goes straight west)
    route_coords = [
        [40.0, -74.0],
        [40.0, -75.0],
        [40.0, -76.0],
        [40.0, -77.0],
        [40.0, -78.0],
    ]
    # Total distance is approx 210 miles (less than 450 miles)
    optimizer = RouteOptimizer(route_coords, 340000)  # ~211 miles
    result = optimizer.optimize(corridor_width_miles=5.0)

    assert result["distance_miles"] <= 450
    assert len(result["fuel_stops"]) == 0
    assert result["estimated_total_fuel_cost"] == 0.0
    assert result["total_gallons_needed"] == round(result["distance_miles"] / 10.0, 1)


def test_optimization_long_trip_multiple_stops(db):
    # Route: start at (40.0, -74.0) to (40.0, -90.0) -> approx 830 miles.
    # We will seed three stations:
    # Station A: at distance ~300 miles, price $3.00/gal
    # Station B: at distance ~400 miles, price $2.50/gal
    # Station C: at distance ~700 miles, price $2.80/gal

    # 40.0, -74.0 to 40.0, -90.0 is roughly:
    # -74.0 is start
    # -79.5 is ~300 miles
    # -81.3 is ~400 miles
    # -87.1 is ~700 miles

    FuelStation.objects.create(
        opis_id=1,
        rack_id=10,
        name="Station A Cheap-ish",
        address="Road A",
        city="City A",
        state="PA",
        latitude=40.0,
        longitude=-78.0,
        retail_price=Decimal("3.00"),
    )
    FuelStation.objects.create(
        opis_id=2,
        rack_id=10,
        name="Station B Cheapest",
        address="Road B",
        city="City B",
        state="OH",
        latitude=40.0,
        longitude=-82.0,
        retail_price=Decimal("2.50"),
    )
    FuelStation.objects.create(
        opis_id=3,
        rack_id=10,
        name="Station C Final Stop",
        address="Road C",
        city="City C",
        state="IN",
        latitude=40.0,
        longitude=-86.0,
        retail_price=Decimal("2.80"),
    )

    route_coords = [
        [40.0, -74.0],
        [40.0, -78.0],
        [40.0, -82.0],
        [40.0, -86.0],
        [40.0, -90.0],
    ]
    # Total distance is roughly 830 miles
    total_meters = 1335000  # ~830 miles

    optimizer = RouteOptimizer(route_coords, total_meters)
    result = optimizer.optimize(corridor_width_miles=15.0)

    # The vehicle cannot reach the destination directly (830 miles > 450 max leg).
    # Since Station B is cheaper than Station A and within reach (400 miles < 450),
    # the optimal path should skip A and stop at B.
    # From B (~400 miles), the remaining distance to destination is 430 miles (which is <= 450 miles).
    # Wait, can we reach the destination directly from B? Yes, 430 miles <= 450.
    # But wait, from B to C is 300 miles, and C is $2.80/gal.
    # Let's see:
    # If we stop at B and go to destination:
    # - Leg 1 (0 to B, 400 miles): refill at B for 400 miles of fuel (40 gal * $2.50 = $100).
    # - Leg 2 (B to Destination, 430 miles): fuel consumed is 43 gal. This fuel is bought at B (since we filled up at B).
    #   Cost is 43 gal * $2.50 = $107.50.
    #   Total cost = $207.50.
    # If we stop at B and C:
    # - Leg 1 (0 to B, 400 miles): refill at B (40 gal * $2.50 = $100).
    # - Leg 2 (B to C, 300 miles): refill at C (30 gal * $2.80 = $84.00).
    # - Leg 3 (C to Destination, 130 miles): fuel consumed is 13 gal at C's price (13 * $2.80 = $36.40).
    #   Total cost = 100 + 84 + 36.40 = $220.40.
    # So stopping only at B is cheaper ($207.50 vs $220.40)!
    # The algorithm should choose to stop ONLY at B!

    assert len(result["fuel_stops"]) == 1
    assert result["fuel_stops"][0]["station_name"] == "Station B Cheapest"
    assert result["fuel_stops"][0]["price_per_gallon"] == 2.50
    assert result["estimated_total_fuel_cost"] == round(
        result["distance_miles"] / 10.0 * 2.50, 2
    )


def test_optimization_impossible_trip():
    # Route: 1,000 miles, but no stations seeded.
    # Should raise ImpossibleRouteError
    route_coords = [
        [40.0, -74.0],
        [40.0, -90.0],
    ]
    optimizer = RouteOptimizer(route_coords, 1609344)  # 1000 miles
    with pytest.raises(ImpossibleRouteError):
        optimizer.optimize(corridor_width_miles=5.0)
