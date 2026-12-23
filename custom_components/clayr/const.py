"""Constants for Clayr, the day planner."""

DOMAIN = "clayr"
TITLE = "Day planner"

CONF_CALENDARS = "calendars"
CONF_TODO_LISTS = "todo_lists"
CONF_WEATHER = "weather"
CONF_PEOPLE = "people"

EVENT_UPDATED = f"{DOMAIN}_updated"

# How often the calendars, to-do lists and weather are read again (BR-READ-02).
REFRESH_MINUTES = 5
# How long to wait after a job changes before rebuilding the days (BR-READ-02).
JOB_DEBOUNCE_SECONDS = 1.0
