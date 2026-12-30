"""Constants for Clayr, the day planner."""

DOMAIN = "clayr"
TITLE = "Day planner"

CONF_CALENDARS = "calendars"
CONF_TODO_LISTS = "todo_lists"
CONF_WEATHER = "weather"
CONF_PEOPLE = "people"
CONF_CLIMATE = "climate"
CONF_INDOOR = "indoor_temperature"
CONF_POWER_USE = "power_use"
CONF_SOLAR = "solar_power"
CONF_BATTERY = "home_battery"
CONF_CAR_PLUGGED = "car_plugged_in"
CONF_CAR_CHARGING = "car_charging"
CONF_CAR_POWER = "car_power"
ENERGY_KEYS = (CONF_POWER_USE, CONF_SOLAR, CONF_BATTERY, CONF_CAR_PLUGGED, CONF_CAR_CHARGING, CONF_CAR_POWER)

EVENT_UPDATED = f"{DOMAIN}_updated"

# How often the calendars, to-do lists and weather are read again (BR-READ-02).
REFRESH_MINUTES = 5
# How long to wait after a job changes before sending new days (BR-READ-02): short, so a
# Done tapped on the card shows straight away, but long enough to batch a burst of changes.
JOB_DEBOUNCE_SECONDS = 0.2
