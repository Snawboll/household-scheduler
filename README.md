# Clayr day planner

A Home Assistant integration and dashboard card that shows a whole day at a glance, for today and the
next 6 days: events from your calendars, jobs from
[Household Management](https://github.com/Snawboll/household-management), to-dos with due dates, open job
sessions and the weather.

Clayr reads your other integrations; it doesn't change them. The only thing the card can change is a job,
when you tap **Done** or **Snooze** on it, and then through Household Management's own actions.

## What a day shows

- **Week strip:** seven days with the weather and marks for events, jobs and anything overdue. Tap a day to open it.
- **Heads up (today):** overdue jobs and overdue to-dos.
- **Events:** all-day items, then timed events in order, with a "now" line on today.
- **Jobs:** open sessions first, then each person's jobs by room, with routine jobs together at the top.
  A job is on a day if it's routine (the Routine label), scheduled (it has a due date or repeats) or
  needed now. Overdue and needed jobs show on today. Later repeats are worked out from the interval and marked "about".
  Each job has **Done** and, where it has a due date, **Snooze** (to tomorrow).
- **To-dos due:** items from your chosen lists that are due that day.

## Install

1. In HACS, add this repository as a custom repository (category Integration) and download **Clayr day planner**.
2. Restart Home Assistant.
3. Settings › Devices & services › Add integration › **Clayr day planner**. Pick the calendars, to-do
   lists, weather entity and people. You can change these later with **Configure**.
4. Add the card to a dashboard:

```yaml
type: custom:clayr-card
# optional:
title: Day planner
person: person.alex   # start filtered to one person (Everyone is the default)
```

The card is added to the dashboard resources by itself. If your dashboards are in YAML mode, the card is
loaded with the frontend instead.

## E-paper screen

Clayr also draws today (or a day ahead) as an 800x480 black-and-white picture for a 7.5"
e-paper screen such as the Seeed reTerminal E1001: the week along the top, the day's weather and
temperatures on the left (with a short black bar when rain, storms or a cool change are coming),
and the day's and the coming days' events with the next reminders on the right. Jobs stay on the
card. Configure shows the picture's address,
which has its own random key and works only on your local network; add `?day=1` to
`?day=6` for days ahead, or `?view=power` for the house's electricity now. `esphome/clayr-screen.yaml`
is a ready ESPHome config for the reTerminal: put the address in your ESPHome secrets as
`clayr_screen_url`, flash it, and add the device to Home Assistant. Its white buttons show the
previous and next day, or held, the first and last day of the week. The green one shows the
electricity (until the next :00 or :30, or another press), or held, switches between a white and
a black background. On battery it sleeps
between updates (every 30 minutes from 6am to 10pm) and any button wakes it; create
`input_boolean.dark_mirror_stay_awake` in Home Assistant and turn it on to keep it awake, for
USB power or an update over Wi-Fi.

On today the card can also show the temperature now, energy (power used, solar, the home
battery and a car charger) and a ducted air conditioner with zones; the screen shows the
temperature now on its graph. Pick the entities in Configure; the air con is a small YAML
layout, for example:

```yaml
mode: input_select.ac_mode           # Heating / Cooling / Off
unit: climate.ducted_unit            # on = running
smart: input_boolean.ac_smart_control
guard: input_boolean.ac_supply_air_guard
pause: binary_sensor.price_spike
zones:
  - name: Lounge
    damper: climate.lounge_zone      # anything but off = open
    temperature: sensor.lounge_temperature
    target: input_number.lounge_target
    thermostat: input_boolean.lounge_thermostat
    wants: input_boolean.lounge_wants_ac
```

The screen's text is [DejaVu Sans](https://dejavu-fonts.github.io/), shipped in `fonts/` under the
Bitstream Vera licence (the DejaVu changes are in the public domain).

## Also

- **Action `clayr.get_day`** returns a day or several (`date`, `days`) as response data, for scripts,
  automations and assistants.
- **`sensor.clayr_today`** says today in one line, such as "3 events, 5 jobs, 2 to-dos".

## Requirements

Home Assistant 2026.11 or later. Jobs need Household Management; without it the planner still shows
events, to-dos and weather.

See [docs/REQUIREMENTS.md](docs/REQUIREMENTS.md) for exactly how it behaves.
