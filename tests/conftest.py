"""Keep the test run off the network.

The specialists' page asks OpenStreetMap for each defect's road class and the
schools, hospitals and clinics near it (``app/reporting/osm_exposure.py``). A
test run must not depend on a third-party service, so both network calls are
replaced with one that refuses, which is the same thing the app sees when the
service is down; the tests that want real answers call the saved originals with
a fake HTTP opener.

The stub is swapped in by hand rather than through ``monkeypatch`` on purpose:
depending on ``monkeypatch`` here would set it up before a module's own autouse
fixtures, and their teardown would then run while a test's ``monkeypatch``
patches are still in place.
"""

from __future__ import annotations

import pytest

from app.reporting import osm_exposure, places


@pytest.fixture(autouse=True)
def offline_osm():
    """Make every lookup fail the way a broken service would."""

    def refuse(*_args, **_kwargs):
        raise osm_exposure.ExposureError("the test run does not reach the network")

    def refuse_place(*_args, **_kwargs):
        raise places.PlaceError("the test run does not reach the network")

    saved = (
        osm_exposure.road_class_at,
        osm_exposure.sensitive_sites,
        osm_exposure.road_presence,
        places.lookup,
    )
    osm_exposure.road_class_at = refuse
    osm_exposure.sensitive_sites = refuse
    osm_exposure.road_presence = refuse
    places.lookup = refuse_place
    osm_exposure.clear_cache()
    places.clear_cache()
    try:
        yield
    finally:
        (
            osm_exposure.road_class_at,
            osm_exposure.sensitive_sites,
            osm_exposure.road_presence,
            places.lookup,
        ) = saved
        osm_exposure.clear_cache()
        places.clear_cache()
