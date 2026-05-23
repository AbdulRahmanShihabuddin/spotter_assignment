from django.db import models


class CachedRoute(models.Model):
    origin = models.CharField(max_length=255)
    destination = models.CharField(max_length=255)

    # MD5 hash of lowercased and stripped (origin + ":" + destination)
    route_hash = models.CharField(max_length=32, unique=True, db_index=True)

    # Store the OSRM/Routing response (polyline, coordinates, distance, duration, etc.)
    response_json = models.JSONField()

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Cached Route"
        verbose_name_plural = "Cached Routes"

    def __str__(self):
        return f"Route: {self.origin} to {self.destination} (Cached)"
