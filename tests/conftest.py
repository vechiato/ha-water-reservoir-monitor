"""Shared fixtures."""

from collections.abc import Callable
import json
from pathlib import Path

import pytest
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.uk_water_reservoir_monitor.england import API, COLLECTION, newest_report, newest_series

FIX = Path(__file__).parent / "fixtures"


@pytest.fixture
def gov_uk(aioclient_mock: AiohttpClientMocker) -> Callable[..., None]:
    """Serve the saved GOV.UK answers. `body` and `svg` change the newest report and its map."""
    collection = json.loads((FIX / "collection.json").read_text())
    index = json.loads((FIX / "report_index.json").read_text())
    series, (report, _) = newest_series(collection), newest_report(index)
    real_body = (FIX / "reports" / "2026-12-22.html").read_text()
    real_svg = (FIX / "maps" / "Weekly_Reservoir_22Dec_V3.svg").read_text()

    def serve(body: str = real_body, svg: str = real_svg) -> None:
        aioclient_mock.clear_requests()
        aioclient_mock.get(API + COLLECTION, json=collection)
        aioclient_mock.get(API + series, json=index)
        aioclient_mock.get(API + report, json={"details": {"body": body}})
        for part in body.split('src="')[1:]:
            aioclient_mock.get(part.split('"')[0], text=svg)

    return serve
