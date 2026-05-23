import os
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "route_planner.settings")


@pytest.fixture(autouse=True)
def enable_db_access_for_all_tests(db):
    """Enables DB access for all tests automatically."""
    pass
