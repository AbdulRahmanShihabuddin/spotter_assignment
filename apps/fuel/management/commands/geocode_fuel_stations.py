import time
import hashlib
import requests
from django.db import models
from django.core.management.base import BaseCommand
from django.db import transaction
from apps.fuel.models import FuelStation
from django.conf import settings

# Approximate centroids of US states to enable high-performance mock geocoding
STATE_CENTROIDS = {
    "AL": (32.3182, -86.9023),
    "AK": (63.5887, -154.4930),
    "AZ": (34.0489, -111.0937),
    "AR": (34.9697, -92.3731),
    "CA": (36.7783, -119.4179),
    "CO": (39.5501, -105.7821),
    "CT": (41.6032, -73.0877),
    "DE": (38.9108, -75.5277),
    "FL": (27.9944, -81.7603),
    "GA": (32.1656, -82.9001),
    "HI": (19.8987, -155.6659),
    "ID": (44.0682, -114.7420),
    "IL": (40.6331, -89.3985),
    "IN": (40.5512, -85.6024),
    "IA": (41.8780, -93.0977),
    "KS": (39.0119, -98.4842),
    "KY": (37.8393, -84.2700),
    "LA": (31.2448, -92.1450),
    "ME": (45.2538, -69.4455),
    "MD": (39.0458, -76.6413),
    "MA": (42.4072, -71.3824),
    "MI": (43.3266, -84.5360),
    "MN": (45.6945, -93.9002),
    "MS": (32.3547, -89.3985),
    "MO": (37.9643, -91.8318),
    "MT": (46.8797, -110.3626),
    "NE": (41.4925, -99.9018),
    "NV": (38.8026, -116.4194),
    "NH": (43.1939, -71.5724),
    "NJ": (40.0583, -74.4057),
    "NM": (34.5199, -105.8701),
    "NY": (43.2994, -74.2179),
    "NC": (35.7596, -79.0193),
    "ND": (47.5515, -101.0020),
    "OH": (40.4173, -82.9071),
    "OK": (35.0078, -97.0929),
    "OR": (43.8041, -120.5542),
    "PA": (41.2033, -77.1945),
    "RI": (41.5801, -71.4774),
    "SC": (33.8361, -81.1637),
    "SD": (44.3683, -100.3364),
    "TN": (35.5175, -86.5804),
    "TX": (31.9686, -99.9018),
    "UT": (39.3210, -111.0937),
    "VT": (44.5588, -72.5778),
    "VA": (37.4316, -78.6569),
    "WA": (47.7511, -120.7401),
    "WV": (38.5976, -80.4549),
    "WI": (43.7844, -88.7879),
    "WY": (42.7560, -107.3025),
}


class Command(BaseCommand):
    help = "Geocode fuel stations missing coordinates using Nominatim, OpenRouteService, or a Mock generator."

    def add_arguments(self, parser):
        parser.add_argument(
            "--limit",
            type=int,
            default=0,
            help="Limit the number of stations to geocode (0 for all).",
        )
        parser.add_argument(
            "--provider",
            type=str,
            default="nominatim",
            choices=["nominatim", "ors"],
            help="Geocoding provider to use.",
        )
        parser.add_argument(
            "--mock",
            action="store_true",
            help="Generate deterministic coordinates offline without making API calls.",
        )

    def handle(self, *args, **options):
        limit = options["limit"]
        provider = options["provider"]
        use_mock = options["mock"]

        # Fetch stations missing latitude or longitude
        stations = FuelStation.objects.filter(
            models.Q(latitude__isnull=True) | models.Q(longitude__isnull=True)
        )

        if limit > 0:
            stations = stations[:limit]

        total_stations = stations.count()
        if total_stations == 0:
            self.stdout.write(self.style.SUCCESS("All stations already geocoded!"))
            return

        self.stdout.write(
            self.style.WARNING(
                f"Found {total_stations} stations to geocode. Provider: {provider if not use_mock else 'MOCK'}..."
            )
        )

        updated_stations = []
        success_count = 0
        fail_count = 0

        # Session for HTTP requests
        session = requests.Session()
        session.headers.update(
            {"User-Agent": "FuelOptimizedRoutePlanner/1.0 (contact@fuelplanner.com)"}
        )

        for i, station in enumerate(stations, 1):
            if use_mock:
                # Deterministic coordinate generation inside correct state
                state = station.state.strip().upper()
                centroid = STATE_CENTROIDS.get(
                    state, (39.8283, -98.5795)
                )  # Default to US Center

                # Use hash of address to create a deterministic offset within ~1 degree (approx 70 miles)
                address_hash = hashlib.md5(station.address.encode("utf-8")).digest()
                # Map bytes to float in range [-0.5, 0.5]
                lat_offset = (address_hash[0] / 255.0) - 0.5
                lon_offset = (address_hash[1] / 255.0) - 0.5

                # Apply offset to state centroid
                station.latitude = round(centroid[0] + lat_offset, 6)
                station.longitude = round(centroid[1] + lon_offset, 6)
                updated_stations.append(station)
                success_count += 1

                if i % 1000 == 0 or i == total_stations:
                    self.stdout.write(
                        f"MOCK: Processed {i}/{total_stations} stations..."
                    )
                continue

            # Real geocoding workflow
            address_query = f"{station.address}, {station.city}, {station.state}, USA"
            self.stdout.write(f"[{i}/{total_stations}] Geocoding: {address_query}")

            lat, lon = None, None

            if provider == "nominatim":
                # Nominatim strict rate limit: 1 request per second
                time.sleep(1.0)
                url = "https://nominatim.openstreetmap.org/search"
                params = {"q": address_query, "format": "json", "limit": 1}

                retries = 3
                for attempt in range(retries):
                    try:
                        response = session.get(url, params=params, timeout=10)
                        if response.status_code == 200:
                            data = response.json()
                            if data:
                                lat = float(data[0]["lat"])
                                lon = float(data[0]["lon"])
                            break
                        elif response.status_code == 429:
                            # Backoff on rate limit
                            wait_time = (attempt + 1) * 5
                            self.stdout.write(
                                self.style.WARNING(
                                    f"Rate limited (429). Retrying in {wait_time}s..."
                                )
                            )
                            time.sleep(wait_time)
                        else:
                            self.stderr.write(f"HTTP error {response.status_code}")
                            break
                    except Exception as e:
                        self.stderr.write(f"Error connecting: {str(e)}")
                        time.sleep(2)

            elif provider == "ors":
                # OpenRouteService Geocoding (Pelias API)
                api_key = getattr(settings, "ORS_API_KEY", "")
                if not api_key:
                    self.stderr.write(
                        self.style.ERROR("ORS_API_KEY not found in settings!")
                    )
                    return

                url = "https://api.openrouteservice.org/geocode/search"
                params = {"text": address_query, "api_key": api_key, "size": 1}

                try:
                    response = session.get(url, params=params, timeout=10)
                    if response.status_code == 200:
                        data = response.json()
                        if data and "features" in data and len(data["features"]) > 0:
                            coords = data["features"][0]["geometry"]["coordinates"]
                            lon = float(coords[0])
                            lat = float(coords[1])
                    else:
                        self.stderr.write(
                            f"ORS HTTP error {response.status_code}: {response.text}"
                        )
                except Exception as e:
                    self.stderr.write(f"ORS error: {str(e)}")

                # ORS allows ~40 requests per minute
                time.sleep(1.5)

            if lat is not None and lon is not None:
                station.latitude = lat
                station.longitude = lon
                updated_stations.append(station)
                success_count += 1
            else:
                self.stderr.write(
                    self.style.ERROR(f"Failed to geocode: {address_query}")
                )
                fail_count += 1

            # Perform bulk update in batches of 100 for safety and efficiency
            if len(updated_stations) >= 100:
                with transaction.atomic():
                    FuelStation.objects.bulk_update(
                        updated_stations, fields=["latitude", "longitude"]
                    )
                updated_stations = []

        # Update remaining stations
        if updated_stations:
            with transaction.atomic():
                FuelStation.objects.bulk_update(
                    updated_stations, fields=["latitude", "longitude"]
                )

        self.stdout.write(
            self.style.SUCCESS(
                f"Geocoding complete! Success: {success_count}, Failed: {fail_count}."
            )
        )
