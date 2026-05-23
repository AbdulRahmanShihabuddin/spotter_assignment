from django.urls import path
from apps.optimization.views import RouteOptimizationView

app_name = "optimization"

urlpatterns = [
    path("optimize/", RouteOptimizationView.as_view(), name="route-optimize"),
]
