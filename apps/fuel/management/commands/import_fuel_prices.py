import csv
import os
from decimal import Decimal, InvalidOperation
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from apps.fuel.models import FuelStation


class Command(BaseCommand):
    help = "Import fuel prices from a CSV file into the database."

    def add_arguments(self, parser):
        parser.add_argument(
            "csv_file",
            type=str,
            nargs="?",
            default="fuel-prices-for-be-assessment.csv",
            help="Path to the fuel prices CSV file.",
        )

    def handle(self, *args, **options):
        csv_file_path = options["csv_file"]

        if not os.path.exists(csv_file_path):
            self.stderr.write(self.style.ERROR(f"File not found: {csv_file_path}"))
            raise CommandError(f"CSV file does not exist at {csv_file_path}")

        self.stdout.write(
            self.style.WARNING(f"Starting import from {csv_file_path}...")
        )

        stations_by_opis_id = {}
        row_count = 0
        invalid_count = 0
        duplicate_count = 0

        with open(csv_file_path, mode="r", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)

            # Verify required columns exist
            required_cols = {
                "OPIS Truckstop ID",
                "Truckstop Name",
                "Address",
                "City",
                "State",
                "Rack ID",
                "Retail Price",
            }
            if not required_cols.issubset(reader.fieldnames or []):
                raise CommandError(
                    f"CSV missing one of the required columns: {required_cols}"
                )

            for row in reader:
                row_count += 1
                try:
                    # Clean and validate fields
                    opis_id_raw = row["OPIS Truckstop ID"].strip()
                    name = row["Truckstop Name"].strip()
                    address = row["Address"].strip()
                    city = row["City"].strip()
                    state = row["State"].strip()
                    rack_id_raw = row["Rack ID"].strip()
                    price_raw = row["Retail Price"].strip()

                    if not (
                        opis_id_raw
                        and name
                        and address
                        and city
                        and state
                        and rack_id_raw
                        and price_raw
                    ):
                        self.stderr.write(
                            self.style.WARNING(
                                f"Row {row_count}: Skipped due to missing values."
                            )
                        )
                        invalid_count += 1
                        continue

                    opis_id = int(opis_id_raw)
                    rack_id = int(rack_id_raw)
                    retail_price = Decimal(price_raw)

                    if retail_price <= 0:
                        self.stderr.write(
                            self.style.WARNING(
                                f"Row {row_count}: Skipped due to non-positive price ({retail_price})."
                            )
                        )
                        invalid_count += 1
                        continue

                    # Create standard model instance (lat/long empty for now)
                    station = FuelStation(
                        opis_id=opis_id,
                        rack_id=rack_id,
                        name=name,
                        address=address,
                        city=city,
                        state=state,
                        retail_price=retail_price,
                    )

                    # Deduplication: if we have seen this opis_id, keep the one with the LOWER price
                    if opis_id in stations_by_opis_id:
                        duplicate_count += 1
                        existing_station = stations_by_opis_id[opis_id]
                        if retail_price < existing_station.retail_price:
                            stations_by_opis_id[opis_id] = station
                    else:
                        stations_by_opis_id[opis_id] = station

                except (ValueError, InvalidOperation) as e:
                    self.stderr.write(
                        self.style.WARNING(
                            f"Row {row_count}: Validation error: {str(e)}"
                        )
                    )
                    invalid_count += 1

        self.stdout.write(
            self.style.NOTICE(
                f"Parsed {row_count} rows. Found {len(stations_by_opis_id)} unique physical stations."
            )
        )
        self.stdout.write(
            self.style.NOTICE(
                f"Skipped: {invalid_count} invalid rows, {duplicate_count} duplicate entries resolved."
            )
        )

        # Bulk upsert into database
        stations_to_save = list(stations_by_opis_id.values())

        with transaction.atomic():
            # Use Django's bulk_create with conflict resolution for PostgreSQL
            # If the opis_id already exists, we overwrite its pricing and details
            created_or_updated = FuelStation.objects.bulk_create(
                stations_to_save,
                update_conflicts=True,
                update_fields=[
                    "rack_id",
                    "name",
                    "address",
                    "city",
                    "state",
                    "retail_price",
                ],
                unique_fields=["opis_id"],
            )

        self.stdout.write(
            self.style.SUCCESS(
                f"Successfully upserted {len(created_or_updated)} fuel stations into the database."
            )
        )
