from rest_framework import status, views
from rest_framework.response import Response
from drf_spectacular.utils import extend_schema
from apps.routing.services import RoutingService
from apps.optimization.services import RouteOptimizer, ImpossibleRouteError
from apps.optimization.serializers import (
    RouteOptimizationRequestSerializer,
    RouteOptimizationResponseSerializer,
)


class RouteOptimizationView(views.APIView):
    """
    POST /api/v1/routes/optimize/
    Calculates the fuel-optimized route and required fuel stops between a start location and destination in the US.
    """

    @extend_schema(
        request=RouteOptimizationRequestSerializer,
        responses={
            200: RouteOptimizationResponseSerializer,
            400: extend_schema(description="Invalid request or geocoding failed"),
            422: extend_schema(description="Impossible route due to fuel segments"),
            500: extend_schema(description="Internal server or routing service down"),
        },
        description="Calculate the optimal route and fuel stops for a US trip given a vehicle range of 500 miles.",
    )
    def post(self, request, *args, **kwargs):
        serializer = RouteOptimizationRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        start_location = serializer.validated_data["start"]
        destination_location = serializer.validated_data["destination"]

        try:
            # 1. Geocode start and destination to (lat, lon)
            start_coords = RoutingService.geocode_address(start_location)
            end_coords = RoutingService.geocode_address(destination_location)
        except ValueError as e:
            return Response(
                {"error": "GeocodingError", "message": str(e)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            # 2. Fetch full route from RoutingService (OSRM)
            route_data = RoutingService.get_route(start_coords, end_coords)
        except Exception as e:
            return Response(
                {
                    "error": "RoutingError",
                    "message": f"Could not compute route between locations. Details: {str(e)}",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        # 3. Initialize optimizer and run the DP algorithm
        optimizer = RouteOptimizer(
            route_coordinates=route_data["route_coordinates"],
            total_distance_meters=route_data["distance_meters"],
        )

        custom_corridor = serializer.validated_data.get("corridor_width")
        optimization_result = None
        last_error = None

        if custom_corridor is not None:
            try:
                optimization_result = optimizer.optimize(
                    corridor_width_miles=custom_corridor
                )
            except ImpossibleRouteError as e:
                last_error = e
        else:
            # Dynamic fallback: try wider corridors sequentially to resolve sparse/mock coordinates
            widths_to_try = [3.0, 15.0, 50.0, 100.0]
            for width in widths_to_try:
                try:
                    optimization_result = optimizer.optimize(corridor_width_miles=width)
                    break
                except ImpossibleRouteError as e:
                    last_error = e

        if optimization_result is None:
            # Return 422 Unprocessable Entity for impossible fuel segments
            return Response(
                {"error": "ImpossibleRouteError", "message": str(last_error)},
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        # 4. Formulate response payload
        response_payload = {
            "start": start_location,
            "destination": destination_location,
            "distance_miles": optimization_result["distance_miles"],
            "estimated_drive_time_hours": optimization_result[
                "estimated_drive_time_hours"
            ],
            "vehicle_range_miles": optimization_result["vehicle_range_miles"],
            "mpg": optimization_result["mpg"],
            "total_gallons_needed": optimization_result["total_gallons_needed"],
            "estimated_total_fuel_cost": optimization_result[
                "estimated_total_fuel_cost"
            ],
            "fuel_stops": optimization_result["fuel_stops"],
            "route_polyline": route_data["route_polyline"],
            "route_coordinates": route_data["route_coordinates"],
        }

        return Response(response_payload, status=status.HTTP_200_OK)
