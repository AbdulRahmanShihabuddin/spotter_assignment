import math
from apps.fuel.models import FuelStation


class ImpossibleRouteError(Exception):
    """Exception raised when a route cannot be completed due to fuel range constraints."""

    pass


class RouteOptimizer:
    def __init__(
        self, route_coordinates: list[list[float]], total_distance_meters: float
    ):
        # route_coordinates is a list of [latitude, longitude]
        self.route_coordinates = route_coordinates
        # Convert total distance from meters to miles (1 meter = 0.000621371 miles)
        self.total_distance_miles = total_distance_meters * 0.000621371

        # Vehicle Constraints
        self.max_range_miles = 500.0
        self.reserve_miles = 50.0
        self.max_leg_miles = self.max_range_miles - self.reserve_miles  # 450 miles
        self.mpg = 10.0

    @staticmethod
    def haversine_distance(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
        """
        Calculate the great-circle distance between two points on the Earth in miles.
        """
        # Convert decimal degrees to radians
        lat1_rad, lon1_rad, lat2_rad, lon2_rad = map(
            math.radians, [lat1, lon1, lat2, lon2]
        )

        # Haversine formula
        dlon = lon2_rad - lon1_rad
        dlat = lat2_rad - lat1_rad
        a = (
            math.sin(dlat / 2) ** 2
            + math.cos(lat1_rad) * math.cos(lat2_rad) * math.sin(dlon / 2) ** 2
        )
        c = 2 * math.asin(math.sqrt(a))
        r = 3956.0  # Radius of Earth in miles
        return c * r

    def _precompute_cumulative_distances(self) -> list[float]:
        """
        Precompute the cumulative distance in miles at each coordinate point along the route.
        """
        cumulative = [0.0]
        current_sum = 0.0
        for i in range(1, len(self.route_coordinates)):
            lat1, lon1 = self.route_coordinates[i - 1]
            lat2, lon2 = self.route_coordinates[i]
            dist = self.haversine_distance(lat1, lon1, lat2, lon2)
            current_sum += dist
            cumulative.append(current_sum)
        return cumulative

    def _get_candidate_stations(self, corridor_width_miles: float = 3.0) -> list[dict]:
        """
        Find fuel stations close to the route using bounding box filtering and Haversine distance.
        Projects stations onto the route to assign a 'distance into trip'.
        """
        if not self.route_coordinates:
            return []

        lats = [pt[0] for pt in self.route_coordinates]
        lons = [pt[1] for pt in self.route_coordinates]

        min_lat = min(lats)
        max_lat = max(lats)
        min_lon = min(lons)
        max_lon = max(lons)

        # Convert miles to approximate degrees: 1 degree latitude ~ 69 miles
        # Add buffer to the bounding box
        degree_buffer = corridor_width_miles / 69.0

        # Filter stations inside bounding box using Django ORM
        # This uses DB indexes on latitude and longitude
        bbox_stations = FuelStation.objects.filter(
            latitude__range=(min_lat - degree_buffer, max_lat + degree_buffer),
            longitude__range=(min_lon - degree_buffer, max_lon + degree_buffer),
        )

        # Precompute route cumulative distances
        cumulative_distances = self._precompute_cumulative_distances()

        # We downsample route points to speed up projection if route has too many points
        # Downsampling to 200 points is more than enough for projection accuracy
        num_points = len(self.route_coordinates)
        step = max(1, num_points // 200)
        sampled_route_indices = list(range(0, num_points, step))
        if (num_points - 1) not in sampled_route_indices:
            sampled_route_indices.append(num_points - 1)

        candidates = []
        for station in bbox_stations:
            station_lat = float(station.latitude)
            station_lon = float(station.longitude)

            # Find the closest point index on the route
            min_dist = float("inf")
            closest_idx = 0

            for idx in sampled_route_indices:
                pt_lat, pt_lon = self.route_coordinates[idx]
                dist = self.haversine_distance(station_lat, station_lon, pt_lat, pt_lon)
                if dist < min_dist:
                    min_dist = dist
                    closest_idx = idx

            # If the station is within the corridor width, include it as a candidate
            if min_dist <= corridor_width_miles:
                # Interpolate exact distance into trip
                dist_into_trip = cumulative_distances[closest_idx]

                candidates.append(
                    {
                        "model": station,
                        "distance_into_trip": dist_into_trip,
                        "price": float(station.retail_price),
                        "latitude": station_lat,
                        "longitude": station_lon,
                        "detour_distance": min_dist,
                    }
                )

        # Sort candidate stations by distance into the trip
        candidates.sort(key=lambda x: x["distance_into_trip"])
        return candidates

    def optimize(self, corridor_width_miles: float = 3.0) -> dict:
        """
        Executes the Dynamic Programming solver to find the optimal fuel stops.
        Returns trip statistics and selected fuel stops.
        """
        # Fetch candidate stations sorted by distance into trip
        candidates = self._get_candidate_stations(corridor_width_miles)

        # Nodes:
        # Node 0: Start of the trip
        # Nodes 1..K: Candidate stations
        # Node K+1: Destination

        K = len(candidates)
        D = self.total_distance_miles

        # Construct nodes array
        nodes = []
        # Node 0 (Start)
        nodes.append(
            {
                "name": "Start",
                "distance_into_trip": 0.0,
                "price": 0.0,
                "latitude": self.route_coordinates[0][0],
                "longitude": self.route_coordinates[0][1],
            }
        )

        # Candidate stations
        for c in candidates:
            nodes.append(
                {
                    "name": c["model"].name,
                    "city": c["model"].city,
                    "state": c["model"].state,
                    "distance_into_trip": c["distance_into_trip"],
                    "price": c["price"],
                    "latitude": c["latitude"],
                    "longitude": c["longitude"],
                    "model": c["model"],
                }
            )

        # Node K+1 (Destination)
        nodes.append(
            {
                "name": "Destination",
                "distance_into_trip": D,
                "price": 0.0,
                "latitude": self.route_coordinates[-1][0],
                "longitude": self.route_coordinates[-1][1],
            }
        )

        # DP state: dp[j] is the min cost to reach node j with a FULL tank of fuel.
        # Initialize with infinity
        dp = [float("inf")] * (K + 2)
        parent = [-1] * (K + 2)

        # Base Case: start at distance 0 with 0 cost
        dp[0] = 0.0

        # Fill DP table for stations (j = 1..K)
        for j in range(1, K + 1):
            d_j = nodes[j]["distance_into_trip"]
            price_j = nodes[j]["price"]

            for i in range(j):
                d_i = nodes[i]["distance_into_trip"]
                leg_distance = d_j - d_i

                # Check range constraint: leg distance must be <= 450 miles (500 max range - 50 reserve)
                if leg_distance <= self.max_leg_miles:
                    # Fuel consumed on this leg in gallons
                    gallons_needed = leg_distance / self.mpg
                    # Cost is based on the price of the station at node j (refill)
                    cost = gallons_needed * price_j

                    total_cost = dp[i] + cost
                    if total_cost < dp[j]:
                        dp[j] = total_cost
                        parent[j] = i

        # Fill DP for Destination (j = K+1)
        j = K + 1
        d_j = D  # Total distance

        # Check if we can reach destination directly without any stops (0 stops)
        if d_j <= self.max_leg_miles:
            dp[j] = 0.0
            parent[j] = 0

        # Otherwise, check transitions from all intermediate stops
        for i in range(1, K + 1):
            d_i = nodes[i]["distance_into_trip"]
            leg_distance = d_j - d_i

            if leg_distance <= self.max_leg_miles:
                # Fuel for the last leg is consumed from station i (since we left station i with a full tank)
                gallons_needed = leg_distance / self.mpg
                price_i = nodes[i]["price"]
                cost = gallons_needed * price_i

                total_cost = dp[i] + cost
                if total_cost < dp[j]:
                    dp[j] = total_cost
                    parent[j] = i

        # Check if route is impossible
        if dp[K + 1] == float("inf"):
            raise ImpossibleRouteError(
                f"Cannot complete the trip of {D:.1f} miles without running out of fuel. "
                f"No fuel stations were found within {corridor_width_miles} miles of the route in segments exceeding {self.max_leg_miles} miles."
            )

        # Backtrack to reconstruct the optimal stops
        stops_indices = []
        curr = parent[K + 1]
        while curr > 0:  # Exclude node 0 (Start)
            stops_indices.append(curr)
            curr = parent[curr]

        # Reverse to get chronological order of stops
        stops_indices.reverse()

        fuel_stops = []
        prev_dist = 0.0

        for idx in stops_indices:
            node = nodes[idx]
            dist_into_trip = node["distance_into_trip"]
            # Distance driven since the previous stop or start
            leg_dist = dist_into_trip - prev_dist
            gallons_purchased = leg_dist / self.mpg
            cost = gallons_purchased * node["price"]

            fuel_stops.append(
                {
                    "station_name": node["name"],
                    "city": node["city"],
                    "state": node["state"],
                    "price_per_gallon": round(node["price"], 2),
                    "gallons_purchased": round(gallons_purchased, 1),
                    "estimated_cost": round(cost, 2),
                    "distance_into_trip": round(dist_into_trip, 1),
                }
            )
            prev_dist = dist_into_trip

        # Add last leg statistics
        # The fuel cost of the final leg is accounted for in estimated_total_fuel_cost,
        # but is not listed as a "stop" since we don't purchase fuel at the destination.

        # Calculate total fuel cost
        total_fuel_cost = dp[K + 1]
        total_gallons = D / self.mpg

        return {
            "distance_miles": round(D, 1),
            "estimated_drive_time_hours": round(
                D / 60.0, 1
            ),  # Assuming 60 MPH average speed
            "vehicle_range_miles": int(self.max_range_miles),
            "mpg": int(self.mpg),
            "total_gallons_needed": round(total_gallons, 1),
            "estimated_total_fuel_cost": round(total_fuel_cost, 2),
            "fuel_stops": fuel_stops,
        }
