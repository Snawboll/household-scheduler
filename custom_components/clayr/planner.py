"""The planner: reads the sources, keeps what's slow to read, and builds days on request.

Jobs, sessions and people are read from states every time a day is built
(they're already in memory). Calendars, to-do lists and the forecast are read
through their actions and kept until they change or `REFRESH_MINUTES` pass
(BR-READ-02).
"""

from __future__ import annotations

from datetime import date, timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED, EVENT_STATE_CHANGED
from homeassistant.core import CALLBACK_TYPE, CoreState, Event, HomeAssistant, callback
from homeassistant.helpers.event import async_call_later, async_track_time_change, async_track_time_interval
from homeassistant.util import dt as dt_util

from . import model, sources
from .const import (
    CONF_AIR_CON,
    CONF_CALENDARS,
    CONF_CAR_CHARGING,
    CONF_CAR_PLUGGED,
    CONF_INDOOR,
    CONF_PEOPLE,
    CONF_TODO_LISTS,
    CONF_WEATHER,
    ENERGY_KEYS,
    JOB_DEBOUNCE_SECONDS,
    REFRESH_MINUTES,
)
from .helpers import notify

_LOGGER = logging.getLogger(__name__)


class Planner:
    """One per config entry."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self._events: list[dict[str, Any]] = []
        self._todos: list[dict[str, Any]] = []
        self._weather: dict[date, dict[str, Any]] = {}
        self._hourly: dict[date, list[dict[str, Any]]] = {}
        self._past: list[dict[str, Any]] = []
        self._loaded_for: date | None = None
        self._unsubs: list[CALLBACK_TYPE] = []
        self._rebuild_later: CALLBACK_TYPE | None = None
        self._refresh_later: CALLBACK_TYPE | None = None
        self._wait_started: CALLBACK_TYPE | None = None

    # ------------------------------------------------------------ settings

    @property
    def options(self) -> dict[str, Any]:
        return dict(self.entry.options)

    @property
    def calendars(self) -> list[str]:
        return list(self.options.get(CONF_CALENDARS) or [])

    @property
    def todo_lists(self) -> list[str]:
        return list(self.options.get(CONF_TODO_LISTS) or [])

    @property
    def weather(self) -> str | None:
        return self.options.get(CONF_WEATHER) or None

    @property
    def air_con_layout(self) -> dict[str, Any] | None:
        layout = self.options.get(CONF_AIR_CON)
        return layout if isinstance(layout, dict) else None

    @property
    def indoor(self) -> str | None:
        return self.options.get(CONF_INDOOR) or None

    @property
    def settings(self) -> model.Settings:
        return model.Settings(people=list(self.options.get(CONF_PEOPLE) or []))

    # ------------------------------------------------------------ lifecycle

    async def async_start(self) -> None:
        # BR-READ-02: at Home Assistant's start the calendars and forecast aren't ready yet,
        # so the first read waits until it has started.
        if self.hass.state is CoreState.running:
            await self.async_refresh_sources()
        else:
            self._wait_started = self.hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED, self._started)
        self._unsubs.append(async_track_time_interval(
            self.hass, self._interval_refresh, timedelta(minutes=REFRESH_MINUTES)
        ))
        # BR-DAY-02: a new day starts at local midnight.
        self._unsubs.append(async_track_time_change(self.hass, self._interval_refresh, hour=0, minute=0, second=5))
        self._unsubs.append(self.hass.bus.async_listen(EVENT_STATE_CHANGED, self._state_changed))

    async def _started(self, _event: Any) -> None:
        self._wait_started = None  # a one-time listener is gone once it has fired
        await self.async_refresh_sources()

    @callback
    def async_stop(self) -> None:
        if self._wait_started is not None:
            self._wait_started()
            self._wait_started = None
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        for handle in (self._rebuild_later, self._refresh_later):
            if handle:
                handle()
        self._rebuild_later = self._refresh_later = None

    # ------------------------------------------------------------ reading

    async def async_refresh_sources(self) -> None:
        """Read the calendars, to-do lists and forecast again (BR-READ-02)."""
        tz = dt_util.get_default_time_zone()
        today = dt_util.now().date()
        self._events = await sources.read_events(self.hass, self.calendars, today, model.DAYS, tz)
        self._todos = await sources.read_todos(self.hass, self.todo_lists, tz)
        self._weather = await sources.read_weather(self.hass, self.weather, tz)
        self._hourly = await sources.read_hourly(self.hass, self.weather, tz)
        self._past = await sources.read_past_hours(self.hass, self.weather, tz)
        self._loaded_for = today
        self._notify()

    async def _interval_refresh(self, _now: Any = None) -> None:
        await self.async_refresh_sources()

    @callback
    def _state_changed(self, event: Event) -> None:
        entity_id = event.data.get("entity_id", "")
        if entity_id in self.calendars or entity_id in self.todo_lists or entity_id == self.weather:
            self._schedule_refresh()
            return
        car = (self.options.get(CONF_CAR_PLUGGED), self.options.get(CONF_CAR_CHARGING))
        # BR-SCR-08: the screen shows these. Room temperatures aren't followed (they change
        # every few minutes); they show whenever the picture is drawn.
        watched = model.air_con_entities(self.air_con_layout, temperatures=False) | {self.indoor, *car}
        if entity_id in watched:
            self._schedule_rebuild()
            return
        if entity_id.startswith("person.") or (
            entity_id.startswith("sensor.") and sources.is_jobs_entity(self.hass, entity_id)
        ):
            self._schedule_rebuild()

    @callback
    def _schedule_rebuild(self) -> None:
        if self._rebuild_later is not None:
            return

        @callback
        def _fire(_now: Any) -> None:
            self._rebuild_later = None
            self._notify()

        self._rebuild_later = async_call_later(self.hass, JOB_DEBOUNCE_SECONDS, _fire)

    @callback
    def _schedule_refresh(self) -> None:
        if self._refresh_later is not None:
            return

        async def _fire(_now: Any) -> None:
            self._refresh_later = None
            await self.async_refresh_sources()

        self._refresh_later = async_call_later(self.hass, JOB_DEBOUNCE_SECONDS, _fire)

    # ------------------------------------------------------------ listeners

    @callback
    def _notify(self) -> None:
        notify(self.hass)

    # ------------------------------------------------------------ days

    async def async_days(self, start: date | None = None, count: int = model.DAYS) -> list[dict[str, Any]]:
        today = dt_util.now().date()
        if self._loaded_for != today and self.hass.state is CoreState.running:
            await self.async_refresh_sources()
        return self.days(start, count)

    @callback
    def days(self, start: date | None = None, count: int = model.DAYS) -> list[dict[str, Any]]:
        """BR-DAY-01: today and the next days, from what's cached and the states now."""
        entities = sources.jobs_entities(self.hass)
        return model.build_days(
            today=dt_util.now().date(),
            jobs=sources.read_jobs(self.hass, entities),
            events=self._events,
            todos=self._todos,
            weather=self._weather,
            hourly=self._hourly,
            past=self._past,
            sessions=sources.read_sessions(self.hass, entities),
            settings=self.settings,
            names=sources.person_names(self.hass),
            start=start,
            count=count,
        )

    @callback
    def reminders(self) -> list[dict[str, Any]]:
        """BR-SCR-11: jobs whose remind-ahead time has come and that aren't done, soonest first."""
        return model.reminders(
            sources.read_jobs(self.hass, sources.jobs_entities(self.hass)), dt_util.now().date(),
            sources.person_names(self.hass),
        )

    @callback
    def now(self) -> dict[str, Any]:
        """BR-SCR-13: temperatures and climate entities now."""
        energy = {key: self.options.get(key) for key in ENERGY_KEYS}
        return sources.read_now(self.hass, self.weather, self.indoor, self.air_con_layout, energy)

    @callback
    def people(self) -> list[dict[str, Any]]:
        """Setup's people with their names, for the card's filter."""
        names = sources.person_names(self.hass)
        return [{"person": p, "name": names.get(p, p)} for p in self.settings.people]
