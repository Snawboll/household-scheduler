"""Today's recorded temperatures, read through the recorder itself (BR-WX-03)."""

from __future__ import annotations

from datetime import datetime, timedelta

from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.components.recorder.common import async_wait_recording_done

from custom_components.clayr import sources

WEATHER = "weather.home"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(recorder_mock, enable_custom_integrations):
    """The recorder has to start before Home Assistant does, so this module asks for it first."""
    yield


async def test_past_hours_follow_the_temperature_while_the_state_stays(recorder_mock, hass, freezer):  # BR-WX-03
    tz = dt_util.get_default_time_zone()
    day = datetime(2030, 3, 4, tzinfo=tz)
    freezer.move_to(day + timedelta(hours=5, minutes=50))
    hass.states.async_set(WEATHER, "sunny", {"temperature": 12.3})
    await async_wait_recording_done(hass)
    # The state stays "sunny" all morning; only the temperature attribute changes.
    for hour, minute, temp in ((7, 41, 13.1), (8, 45, 14.7), (9, 49, 16.9), (10, 53, 18.9)):
        freezer.move_to(day + timedelta(hours=hour, minutes=minute))
        hass.states.async_set(WEATHER, "sunny", {"temperature": temp})
        await async_wait_recording_done(hass)
    freezer.move_to(day + timedelta(hours=11, minutes=20))
    got = await sources.read_past_hours(hass, WEATHER, tz)
    temps = {datetime.fromisoformat(h["time"]).hour: h["temp"] for h in got}
    assert temps == {5: 12.3, 6: 12.3, 7: 13.1, 8: 14.7, 9: 16.9, 10: 18.9, 11: 18.9}
    assert all(h["past"] for h in got)
