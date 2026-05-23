import pytest
from unittest.mock import patch
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient
from apps.optimization.services import ImpossibleRouteError


@pytest.fixture
def api_client():
    return APIClient()


@pytest.mark.django_db
def test_optimize_api_success(api_client):
    url = reverse("routes:route-optimize")

    # Mock data to simulate successful geocoding, routing, and optimization
    mock_geocode = (40.7128, -74.0060)
    mock_route = {
        "distance_meters": 160934.4,  # 100 miles
        "duration_seconds": 7200.0,  # 2 hours
        "route_polyline": "_p~iF~ps|U_ulHs~g@_cuZ~ghd@",
        "route_coordinates": [[40.7128, -74.0060], [41.0, -75.0]],
    }
    mock_optimization = {
        "distance_miles": 100.0,
        "estimated_drive_time_hours": 2.0,
        "vehicle_range_miles": 500,
        "mpg": 10,
        "total_gallons_needed": 10.0,
        "estimated_total_fuel_cost": 32.50,
        "fuel_stops": [
            {
                "station_name": "Pilot Travel Center #123",
                "city": "Stroudsburg",
                "state": "PA",
                "price_per_gallon": 3.25,
                "gallons_purchased": 10.0,
                "estimated_cost": 32.50,
                "distance_into_trip": 50.0,
            }
        ],
    }

    with patch(
        "apps.routing.services.RoutingService.geocode_address",
        return_value=mock_geocode,
    ) as mock_geo_func:
        with patch(
            "apps.routing.services.RoutingService.get_route", return_value=mock_route
        ) as mock_route_func:
            with patch(
                "apps.optimization.services.RouteOptimizer.optimize",
                return_value=mock_optimization,
            ) as mock_opt_func:

                payload = {"start": "New York, NY", "destination": "Miami, FL"}
                response = api_client.post(url, data=payload, format="json")

                assert response.status_code == status.HTTP_200_OK
                data = response.json()

                # Check response payload matches the expected schema
                assert data["start"] == "New York, NY"
                assert data["destination"] == "Miami, FL"
                assert data["distance_miles"] == 100.0
                assert data["estimated_drive_time_hours"] == 2.0
                assert data["vehicle_range_miles"] == 500
                assert data["mpg"] == 10
                assert data["total_gallons_needed"] == 10.0
                assert data["estimated_total_fuel_cost"] == 32.50
                assert len(data["fuel_stops"]) == 1
                assert (
                    data["fuel_stops"][0]["station_name"] == "Pilot Travel Center #123"
                )
                assert data["route_polyline"] == "_p~iF~ps|U_ulHs~g@_cuZ~ghd@"
                assert len(data["route_coordinates"]) == 2

                mock_geo_func.assert_any_call("New York, NY")
                mock_geo_func.assert_any_call("Miami, FL")
                mock_route_func.assert_called_once_with(mock_geocode, mock_geocode)
                mock_opt_func.assert_called_once()


@pytest.mark.django_db
def test_optimize_api_geocoding_failure(api_client):
    url = reverse("routes:route-optimize")

    # Simulate geocoder exception
    with patch(
        "apps.routing.services.RoutingService.geocode_address",
        side_effect=ValueError("Could not resolve address: InvalidCity"),
    ):
        payload = {"start": "InvalidCity", "destination": "Miami, FL"}
        response = api_client.post(url, data=payload, format="json")

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        data = response.json()
        assert data["error"] == "GeocodingError"
        assert "Could not resolve address" in data["message"]


@pytest.mark.django_db
def test_optimize_api_impossible_route(api_client):
    url = reverse("routes:route-optimize")

    mock_geocode = (40.7128, -74.0060)
    mock_route = {
        "distance_meters": 1609344.0,  # 1000 miles
        "duration_seconds": 72000.0,
        "route_polyline": "...",
        "route_coordinates": [[40.7128, -74.0060], [25.7617, -80.1918]],
    }

    # Simulate ImpossibleRouteError from optimizer
    with patch(
        "apps.routing.services.RoutingService.geocode_address",
        return_value=mock_geocode,
    ):
        with patch(
            "apps.routing.services.RoutingService.get_route", return_value=mock_route
        ):
            with patch(
                "apps.optimization.services.RouteOptimizer.optimize",
                side_effect=ImpossibleRouteError("Impossible fuel segment"),
            ):

                payload = {"start": "New York, NY", "destination": "Miami, FL"}
                response = api_client.post(url, data=payload, format="json")

                assert response.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
                data = response.json()
                assert data["error"] == "ImpossibleRouteError"
                assert "Impossible fuel segment" in data["message"]
