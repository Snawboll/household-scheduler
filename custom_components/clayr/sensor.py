"""sensor.clayr_today: today in one line, with its counts (BR-OUT-03); sensor.clayr_screen:
changes when the screen's picture of today would change (BR-SCR-08)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.const import EntityCategory
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import model
from .const import DOMAIN
from .helpers import add_listener
from .screen import fingerprint, screen_data_now, screen_jobs


async def async_setup_entry(hass, entry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities([TodaySensor(entry), ScreenSensor(entry)])


class TodaySensor(SensorEntity):
    _attr_has_entity_name = True
    _attr_translation_key = "today"
    _attr_should_poll = False

    def __init__(self, entry) -> None:
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_today"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)}, name="Clayr", entry_type=DeviceEntryType.SERVICE
        )
        self._day: dict[str, Any] | None = None

    async def async_added_to_hass(self) -> None:
        self._refresh()
        self.async_on_remove(add_listener(self.hass, self._changed))

    def _changed(self) -> None:
        self._refresh()
        self.async_write_ha_state()

    def _refresh(self) -> None:
        self._day = self._entry.runtime_data.days(None, 1)[0]

    @property
    def native_value(self) -> str | None:
        return model.today_line(self._day) if self._day else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        if not self._day:
            return {}
        s = self._day["summary"]
        return {
            "date": self._day["date"],
            "events": s["events"],
            "jobs": s["jobs"],
            "overdue": s["overdue"],
            "todos": s["todos"],
        }


class ScreenSensor(TodaySensor):
    """BR-SCR-08: a short code that changes whenever today's picture would change.

    The screen watches it and fetches a new picture when it changes.
    """

    _attr_translation_key = "screen"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:tablet"

    def __init__(self, entry) -> None:
        super().__init__(entry)
        self._attr_unique_id = f"{entry.entry_id}_screen"
        self._code: str | None = None
        self._jobs = 0

    def _refresh(self) -> None:
        planner = self._entry.runtime_data
        data = screen_data_now(planner)
        self._code = fingerprint(data)
        # BR-SCR-09: how many jobs today's picture shows, so the screen's highlight can wrap.
        self._jobs = len(screen_jobs(planner, {**data, "now": planner.now()}))

    @property
    def native_value(self) -> str | None:
        return self._code

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"jobs": self._jobs}
