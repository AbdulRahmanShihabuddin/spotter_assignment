from django.db import models


class FuelStation(models.Model):
    opis_id = models.IntegerField(unique=True, verbose_name="OPIS Truckstop ID")
    rack_id = models.IntegerField(verbose_name="Rack ID")
    name = models.CharField(max_length=255, verbose_name="Truckstop Name")
    address = models.CharField(max_length=255)
    city = models.CharField(max_length=100)
    state = models.CharField(max_length=50)

    # Coordinates can be null initially, populated by geocoding pipeline
    latitude = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True, db_index=True
    )
    longitude = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True, db_index=True
    )

    # Store fuel prices up to 8 decimal places as seen in the CSV (e.g. 3.00733333)
    retail_price = models.DecimalField(max_digits=12, decimal_places=8, db_index=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Fuel Station"
        verbose_name_plural = "Fuel Stations"
        indexes = [
            models.Index(fields=["city"]),
            models.Index(fields=["state"]),
            models.Index(fields=["retail_price"]),
            models.Index(fields=["latitude", "longitude"]),
        ]

    def __str__(self):
        return f"{self.name} - {self.city}, {self.state} (${self.retail_price:.2f}/gal)"
