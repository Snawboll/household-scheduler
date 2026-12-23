"""sensor.clayr_today: today in one line, with its counts (BR-OUT-03)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import model
from .const import DOMAIN
from .helpers import add_listener


async def async_setup_entry(hass, entry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities([TodaySensor(entry)])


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
