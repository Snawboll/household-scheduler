"""Constants for Clayr, the day planner."""

DOMAIN = "clayr"
TITLE = "Day planner"

CONF_CALENDARS = "calendars"
CONF_TODO_LISTS = "todo_lists"
CONF_WEATHER = "weather"
CONF_PEOPLE = "people"
CONF_CLIMATE = "climate"
CONF_INDOOR = "indoor_temperature"

EVENT_UPDATED = f"{DOMAIN}_updated"

# How often the calendars, to-do lists and weather are read again (BR-READ-02).
REFRESH_MINUTES = 5
# How long to wait after a job changes before sending new days (BR-READ-02): short, so a
# Done tapped on the card shows straight away, but long enough to batch a burst of changes.
JOB_DEBOUNCE_SECONDS = 0.2
