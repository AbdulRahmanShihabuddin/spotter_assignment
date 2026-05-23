import pytest
from unittest.mock import patch, MagicMock
from django.core.cache import cache
from apps.routing.models import CachedRoute
from apps.routing.services import RoutingService


@pytest.fixture(autouse=True)
def clear_redis_cache():
    """Clear Redis cache before each test to prevent pollution."""
    cache.clear()


def test_geocode_address_success():
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = [{"lat": "40.7128", "lon": "-74.0060"}]

    with patch("requests.get", return_value=mock_response) as mock_get:
        # First call: hits API
        lat, lon = RoutingService.geocode_address("New York, NY")
        assert lat == 40.7128
        assert lon == -74.0060
        assert mock_get.call_count == 1

        # Second call: hits cache
        lat, lon = RoutingService.geocode_address("New York, NY")
        assert lat == 40.7128
        assert lon == -74.0060
        assert mock_get.call_count == 1  # Should still be 1 (cache hit)


def test_geocode_address_fallback():
    # If the API raises an error or fails, fallback should kick in for test cities
    mock_response = MagicMock()
    mock_response.status_code = 500

    with patch("requests.get", return_value=mock_response):
        lat, lon = RoutingService.geocode_address("Miami, FL")
        assert lat == 25.7617
        assert lon == -80.1918


def test_get_route_caching(db):
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "routes": [
            {
                "distance": 2000000.0,
                "duration": 72000.0,
                "geometry": {"coordinates": [[-74.0060, 40.7128], [-80.1918, 25.7617]]},
            }
        ]
    }

    start_coords = (40.7128, -74.0060)
    end_coords = (25.7617, -80.1918)

    with patch("requests.get", return_value=mock_response) as mock_get:
        # 1. First call: database/cache miss -> calls OSRM
        route_data = RoutingService.get_route(start_coords, end_coords)
        assert route_data["distance_meters"] == 2000000.0
        assert len(route_data["route_coordinates"]) == 2
        assert mock_get.call_count == 1

        # Verify db cache contains the record
        assert CachedRoute.objects.count() == 1

        # 2. Second call: hits Redis cache -> no OSRM call, no DB query
        route_data_2 = RoutingService.get_route(start_coords, end_coords)
        assert route_data_2["distance_meters"] == 2000000.0
        assert mock_get.call_count == 1  # Still 1

        # 3. Clear Redis cache to test PostgreSQL fallback cache
        cache.clear()
        route_data_3 = RoutingService.get_route(start_coords, end_coords)
        assert route_data_3["distance_meters"] == 2000000.0
        assert mock_get.call_count == 1  # Still 1 (PostgreSQL hit)
