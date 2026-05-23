from rest_framework import serializers


class RouteOptimizationRequestSerializer(serializers.Serializer):
    start = serializers.CharField(
        required=True,
        help_text="Start location within the USA (e.g. 'New York, NY')",
        max_length=255,
    )
    destination = serializers.CharField(
        required=True,
        help_text="Destination location within the USA (e.g. 'Miami, FL')",
        max_length=255,
    )
    corridor_width = serializers.FloatField(
        required=False,
        default=None,
        min_value=1.0,
        max_value=200.0,
        help_text="Custom search corridor width in miles (optional, defaults to dynamic search starting at 3.0 miles)",
    )


class FuelStopSerializer(serializers.Serializer):
    station_name = serializers.CharField(help_text="Name of the fuel station")
    city = serializers.CharField(help_text="City where the station is located")
    state = serializers.CharField(help_text="State code")
    price_per_gallon = serializers.FloatField(help_text="Fuel price per gallon")
    gallons_purchased = serializers.FloatField(
        help_text="Gallons purchased to refill the tank"
    )
    estimated_cost = serializers.FloatField(
        help_text="Estimated fuel cost at this stop"
    )
    distance_into_trip = serializers.FloatField(
        help_text="Distance into the trip in miles"
    )


class RouteOptimizationResponseSerializer(serializers.Serializer):
    start = serializers.CharField(help_text="Start address")
    destination = serializers.CharField(help_text="Destination address")
    distance_miles = serializers.FloatField(help_text="Total driving distance in miles")
    estimated_drive_time_hours = serializers.FloatField(
        help_text="Estimated driving time in hours"
    )
    vehicle_range_miles = serializers.IntegerField(
        help_text="Maximum range of the vehicle in miles"
    )
    mpg = serializers.IntegerField(
        help_text="Miles per gallon efficiency of the vehicle"
    )
    total_gallons_needed = serializers.FloatField(
        help_text="Total fuel needed for the trip in gallons"
    )
    estimated_total_fuel_cost = serializers.FloatField(
        help_text="Optimal estimated total fuel cost for the trip"
    )
    fuel_stops = FuelStopSerializer(
        many=True, help_text="Chronological list of optimal fuel stops"
    )
    route_polyline = serializers.CharField(
        help_text="Encoded Google polyline of the route geometry"
    )
    route_coordinates = serializers.ListField(
        child=serializers.ListField(child=serializers.FloatField()),
        help_text="Sequential list of [latitude, longitude] route coordinates",
    )
