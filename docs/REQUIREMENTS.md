# Clayr day planner: requirements

This is the one spec. It describes how the integration and its card behave **now**. When behaviour changes, change the requirement here in the same commit: don't add "from version x" notes. Why things are the way they are lives in the commit history.

Everything here is built. Ideas not built yet are under **Later** at the end.

Each ID is either referenced by a test (in `tests/`) or listed in `tests/test_traceability.py` with the reason it isn't tested; that test fails if an ID is neither, or if a test names an ID that isn't here. IDs are never reused; gaps in the numbers are retired IDs.

## Reading other integrations (BR-READ)
| ID | Requirement |
|---|---|
| BR-READ-01 | Clayr only reads. It uses entities, their attributes and read-only actions (`calendar.get_events`, `todo.get_items`, `weather.get_forecasts`), imports no code from another integration and calls no action that changes anything. Two things change jobs, both through the jobs integration's own actions: the card's Done and Snooze buttons (BR-UI-09) and `clayr.screen_done` for the e-paper screen's green button (BR-SCR-17). |
| BR-READ-02 | Calendars, to-do lists and the forecast are read when Clayr starts (once Home Assistant has finished starting, when it's starting), every 5 minutes, at local midnight, and about a second after a chosen calendar, to-do list or weather entity changes. Jobs, sessions and people are read from their states each time a day is built, and a change to any of them sends new days to the card and the sensor within a fraction of a second. |
| BR-READ-03 | A source that fails or isn't there (its action missing, an error) is left out and logged as a warning; everything else still shows. |

## Setup (BR-SET)
| ID | Requirement |
|---|---|
| BR-SET-01 | Clayr is set up once, from the UI (Settings › Devices & services › Add integration › Clayr day planner). Setup picks the calendars, the to-do lists, the weather entity, the people (in the order their jobs show) and, for the screen, an inside temperature sensor (BR-SCR-13), the air con layout (BR-SCR-16) and the energy entities (BR-SCR-15). Each can be left empty. Jobs and sessions from Household Management are found by themselves. Nothing about a household is in the code. |
| BR-SET-02 | **Configure** shows the same page, filled in with what's set. Saving it reloads the planner. |

## Days (BR-DAY)
| ID | Requirement |
|---|---|
| BR-DAY-01 | A day is built for today and each of the next 6 days, in local time. Nothing before today is built. |
| BR-DAY-02 | A new day starts at local midnight: the sources are read again (BR-READ-02) and the days move on. |
| BR-DAY-03 | Each day has a summary for the week strip: how many events, jobs (including ones in a session), overdue items (jobs and to-dos) and to-dos it has. |

## Calendars (BR-CAL)
| ID | Requirement |
|---|---|
| BR-CAL-01 | Events come from the chosen calendars, with title, location, start and end, and whether they're all day. An event with no start is left out. |
| BR-CAL-02 | An event shows on every day it covers. An all-day event's end date is the day after its last day. A timed event ending exactly at midnight doesn't show on the next day. |
| BR-CAL-03 | A day's events are all-day ones first, then by start time, then by title. A timed event that started on an earlier day is marked as continuing. |

## Jobs (BR-JOB)
| ID | Requirement |
|---|---|
| BR-JOB-01 | Every job sensor of Household Management is a job, found as Household Management's integration API v1 says: in the entity registry by its platform and domain, with the unique id saying what it is; never by entity id, so renamed entities still count, and another integration's sensor is never taken for a job. Only the attributes that API lists are read; new jobs appear without any setup. Each brings its name, kind, status, next due date, overdue flag, repeat interval, estimate, owner, next-time person, room, routine label, action and object, session, stage, timer and remind-ahead time (BR-SCR-11). |
| BR-JOB-02 | A job goes on a day only if it's **routine** (the Routine label), **scheduled** (it has a due date, or repeats) or **needed now** (status needed or in progress, such as a raised ad hoc job or an open once-off job). Any other job, such as an idle ad hoc job with no due date, isn't on any day. There's no time budget: jobs aren't moved between days to fit anyone's time. |
| BR-JOB-03 | A job is the next-time person's if set, otherwise its owner's, otherwise **Anyone**'s. |
| BR-JOB-04 | Overdue, due, in-progress and needed jobs show on today, except a needed job with a later due date, which shows on that date. Other jobs show on their due date (today if it's past). A done once-off job isn't shown. |
| BR-JOB-05 | A repeating job's later repeats in the 7 days are worked out from its interval, counted from the day it shows on, and marked **about**. A worked-out repeat is never overdue. |
| BR-JOB-06 | A day's jobs are grouped by person (setup's people in setup's order, then anyone else by name, then Anyone), and within a person by room (by name, No room last). Within a room: overdue, then due, in progress, needed, then the rest, then worked-out repeats; ties by name. Each person's group says how many jobs it has. |

## Sessions (BR-SES)
| ID | Requirement |
|---|---|
| BR-SES-01 | On today, each open Household Management session (from its sessions sensor, with the session's own sensor for its ticks, both found the same way as jobs, BR-JOB-01) shows as one block with its name, how many of its jobs are done, and the jobs in it that are on today (a job's `session` names its session; an id matches too); those jobs aren't repeated in the person groups. Sessions don't show on later days. |

## To-dos (BR-TODO)
| ID | Requirement |
|---|---|
| BR-TODO-01 | Open items with a due date in the chosen to-do lists show on their due day; overdue ones show on today, marked overdue, first. Items with no due date, and completed items, aren't shown. |

## Weather (BR-WX)
| ID | Requirement |
|---|---|
| BR-WX-01 | The chosen weather entity's daily forecast gives each day its condition, high, low, rain amount and rain chance, matched to the local date. A day past the forecast has none. |
| BR-WX-03 | For today, the hours before the hourly forecast starts come from the recorder's history of the weather entity's temperature: each hour gets the last temperature recorded by its end, marked as past. Where the forecast also has an hour, the forecast's is used. Without the recorder, or on a failure, there are no past hours (BR-READ-03). |
| BR-WX-02 | Where the weather entity has an hourly forecast, each day also gets its hours (time, temperature, rain amount, rain chance, condition), in time order, matched to the local date. A day past the hourly forecast has none. |

## Outputs (BR-OUT)
| ID | Requirement |
|---|---|
| BR-OUT-01 | `clayr.get_day` (optional `date`, today to 6 days ahead; optional `days`, 1 to 7, default 1, stopping at the sixth day ahead) returns `{"days": [...]}` as response data, each day as the card gets it. A date outside the range is refused. |
| BR-OUT-02 | The websocket command `clayr/subscribe` sends the 7 days and the setup's people straight away and again whenever they change. It keeps working after Configure reloads the planner. Each message also has the reminders (BR-SCR-11) and the temperatures, air con and energy now (BR-SCR-13, BR-SCR-15, BR-SCR-16), from the same setup as the screen, and it's sent again every minute so those stay current. |
| BR-OUT-03 | `sensor.clayr_today` says today in one line ("3 events, 5 jobs, 2 to-dos", or "Nothing planned"), with the date and the counts as attributes. |

## Card (BR-UI)
| ID | Requirement |
|---|---|
| BR-UI-01 | The card (`custom:clayr-card`) ships with the integration, is served at `/clayr/clayr-card.js` and is added to the dashboard resources with the version in its URL. |
| BR-UI-02 | A week strip of 7 days at the top, each with its weekday ("Today" for today), date, weather (icon and high) and marks for events, jobs and anything overdue. Tapping a day shows it below. |
| BR-UI-03 | The day shows its date and weather, then its events: all-day ones as chips, timed ones in order with their times ("9am–10am", "from 8pm", "until 11am") and location. On today, an event that has ended is greyed, one under way says "on now", and a "now" line with the time sits before the first event still to come, only when an earlier event is above it. |
| BR-UI-04 | On today, **Heads up** lists overdue jobs and overdue to-dos, at most five, then "and N more". |
| BR-UI-05 | A person filter (Everyone or one of setup's people) shows that person's jobs and Anyone's; events and to-dos stay. The choice is kept per browser; `person:` in the card's options sets where it starts. |
| BR-UI-06 | Jobs show as open sessions first, then each person's group ("Alex · 3 jobs") by room. Each job is a tile at least 230 px wide, so names fit (one to a row on a narrow phone): the Jobs card's own (BR-UI-12), or else Clayr's tile in the same design, which has a coloured left edge (red overdue, amber due or in progress, blue needed, faint amber for one due later or a worked-out repeat), the name (the action small above the object when the job has them) on up to two lines, one status line ("Overdue since Sat 19 Dec", "Due", "Raised 3 days ago", "About due", the stage, a running timer), and the tick on the right. A worked-out repeat always uses Clayr's tile. |
| BR-UI-07 | A person's routine jobs show together under **Routines** first, as lighter outlined tiles; an overdue routine job stays in its room. |
| BR-UI-08 | **To-dos due** lists the day's to-dos with their list's name and time, overdue ones marked. |
| BR-UI-09 | Each job on its day has the tick (**Done**), which calls `household_management.complete_job`, or `household_management.complete_stage` for a staged job (as the Jobs card's tick does: the last stage completes the job), and, if it has a due date or repeats, a **Snooze** button, which calls `household_management.snooze_job` with 1 day. A worked-out ("about") repeat has neither. A short message says what happened or what went wrong. |
| BR-UI-12 | Where the Household Management card offers its card API at version 1 (`docs/JOBS_CARD_API.md`: the `household-job-tile` element with `apiVersion` 1 and a static `openJob`), each job on its day (not a worked-out repeat) is that element, given the job's id, `variant="routine"` under Routines, `actions="snooze"` and `snooze-days="1"`. If the Jobs card's script loads after Clayr's, the card switches to its tiles as soon as it's there. Clayr uses nothing else of the Jobs card. Its `household-job-action` event hides the job at once on `start` and brings it back on `error` (BR-UI-10). With no API, or another major version, Clayr draws its own tiles (BR-UI-06) with its own Done and Snooze (BR-UI-09). |
| BR-UI-13 | Tapping a job (its tile's name, or its heads-up line) opens the Jobs card's own details sheet through the API's `openJob`, where it's offered and finds the job; otherwise the job's entity details. |
| BR-UI-14 | On today, under the day's title, the temperature now as the screen has it (BR-SCR-13): "Now 30° outside, 27° inside". |
| BR-UI-15 | After the day's events, **Later this week** lists the events of the days after the one shown, as the screen does (BR-SCR-14): the weekday and date, the start time for a timed event, and the title. |
| BR-UI-16 | **Reminders** lists the jobs whose remind-ahead time has come (BR-SCR-11) with when each is due, a late one in the error colour, or "No reminders coming up". It shows on every day. |
| BR-UI-17 | On today, **Energy** shows the same as the screen (BR-SCR-15), two to a row, each with an icon. |
| BR-UI-18 | On today, **Air con** shows the same as the screen (BR-SCR-16): the status line, each zone with a dot (filled in the theme's colour when open), its room temperature and target, and the flags. Reminders, Energy and Air con sit side by side where the card is wide enough. |
| BR-UI-10 | A tapped job's tile goes at once, without waiting for Home Assistant. It stays hidden until new days show the job changed, or 30 seconds pass; if the call fails it comes straight back. |
| BR-UI-11 | Under the day's weather, a small graph shows the day's hours across the whole day, midnight to midnight, wherever the forecast or the record starts: the temperature as a line with the day's high and low marked (on today, the hours already past from the record, BR-WX-03, in grey, with the past shaded and a line at the current time), rain from the forecast as bars, and an hour label every 3 hours. A day with fewer than two hours known has no graph. |

## E-paper screen (BR-SCR)

| ID | Requirement |
|---|---|
| BR-SCR-01 | Clayr draws one day as an 800x480 PNG picture for a 7.5" e-paper screen: the week's tiles along the top (BR-SCR-12); under them the day ("Today, Wednesday 30 December", "Tomorrow, …") and its weather line (with the temperature now on today, BR-SCR-13), with its temperature graph on the right; the day's events and to-dos, the rest of the week's events and the air con (BR-SCR-16) on the left; the people's jobs, the reminders and, on today, energy now (BR-SCR-15) on the right; and a footer with when it was drawn, a key to the job marks and the battery level when the screen gives one. Each section sits in its own rounded panel under a bold heading with a small icon (a calendar, a clock, a person, a bell, a bolt, a snowflake), and the day's title is bold. |
| BR-SCR-02 | Every pixel is black or white, because ESPHome drives the reTerminal E1001's panel in black and white only. Text isn't anti-aliased. Light grey (past events, the recorded hours of the graph) is drawn as every other pixel, and the fill under the temperature line as one pixel in four. |
| BR-SCR-03 | On the header's right, the day's temperatures across the whole day, midnight to midnight: on today the recorded hours (BR-WX-03) dotted and the forecast solid, with a line at the current time; the high and low marked; labels at 12am, 6am, 12pm and 6pm. With no hours it says "No hourly forecast". |
| BR-SCR-04 | Jobs show as a column for each person with jobs that day (two people: one column each). Anyone's jobs aren't shown. Within each column, routine jobs come first, then overdue ones, then the rest, each in the day's order (BR-JOB-06). Jobs are in a smaller size than the rest of the picture. A routine job has a round mark and any other job a square one: filled when overdue, half filled when in progress, open otherwise. A staged job shows its stage ("Shopping: Put away (3/3)"). Names too long are cut with "…"; jobs that don't fit are counted as "+N more". |
| BR-SCR-05 | The left side lists the day's events (all day first, then timed ones with their start time, an ended one on today drawn light) and the day's to-dos, overdue ones marked "late", with "+N more" for what doesn't fit. |
| BR-SCR-06 | The picture is served at `/api/clayr/screen/<key>.png` without signing in. The key is long and random, made at the first setup and kept in the config entry; Configure shows the full local address and can make a new key, which stops the old address working. A wrong key gets 404. The picture is served only to the local network: a request through Home Assistant Cloud or from outside the local network gets 403. |
| BR-SCR-07 | `?day=0` to `?day=6` picks today or a day ahead (anything else gets 400); `?battery=0..100` adds the battery level to the footer. |
| BR-SCR-08 | `sensor.clayr_screen` (diagnostic) holds a short code that changes whenever anything today's picture shows changes (today, the week's tiles and events, the reminders, the temperatures, the air con, the car and the battery), so the screen knows when to fetch a new picture. Its `jobs` attribute says how many jobs today's picture shows (BR-SCR-09). |
| BR-SCR-09 | `?select=N` draws the Nth job the picture shows highlighted, white on black. The order is each person's column top to bottom. A number past the last job highlights nothing. |
| BR-SCR-11 | The right side ends with **Reminders**: each job with a remind-ahead time (Household Management's `lead_days`, days before it's due) whose time has come and that isn't done: from that many days before its due date until it's done, late ones included. Soonest due first, each with when it's due ("was due Mon 28 Dec", "due today", "due tomorrow", "due Fri 2 Jan (in 3 days)"), a late one with a filled mark. At most four show; past four, three and "+N more". With none it says "No reminders coming up". `lead_days` is read once Household Management's integration API lists it; until then no job has one. |
| BR-SCR-12 | Along the top, the 7 days (today and the next 6) as tiles, as the card's week strip: the weekday ("Today" for today) and date, a drawing of the weather with the high, how many events and how many of the people's jobs ("1 event · 10 jobs", or "Nothing"), and a filled square when it has an overdue job. The day shown is the dark tile, white on black. |
| BR-SCR-13 | On today, the weather line under the day's title starts with the temperature now: outside from the weather entity's current temperature and inside from the sensor chosen in setup ("Now 30° outside, 27° inside"), each left out when it isn't there. A change to the inside sensor changes `sensor.clayr_screen` (BR-SCR-08) only when it changes the whole degree. |
| BR-SCR-14 | After the day's events and to-dos, **Later this week** lists the events of the days after the one shown, up to the sixth day ahead, in order: the weekday and date, the start time for a timed event, and the title. An event is listed once, on its first day. What doesn't fit is counted as "+N more". |
| BR-SCR-15 | On today, the right side ends with **Energy** (under the reminders): energy now, two to a row, from entities chosen in setup, each left out when not chosen or not available: the power the house is using and solar power in kW ("Using 0.2 kW", "Solar 3.6 kW"), the home battery's level ("Battery 22%"), and the car charger: "Car charging" (with its power when chosen), "Car plugged in, not charging" or "Car not plugged in". Clayr only reads them. The car's plugged-in and charging states, and the battery to the nearest 10%, change `sensor.clayr_screen` (BR-SCR-08); the power figures don't, so they're as of when the picture was drawn. |
| BR-SCR-16 | On today, the left side ends with **Air con** when setup has an air con layout: a ducted unit with zones, described as YAML naming its entities (all optional): `mode` (the master AC mode, such as Heating/Cooling/Off), `unit` (the unit's climate entity, on = running), `smart`, `guard` and `pause` (on/off entities for smart control, a supply air guard and a price pause), and `zones`, each with `name`, `damper` (its climate entity: anything but off is open), `temperature` (the room sensor), `target`, `thermostat` and `wants` (on when the zone wants air con). It shows a status line ("Cooling · running", "Cooling · idle" when a zone wants air con, "Cooling · idle, no zone calling", "Off"); a line per zone (up to four) with a filled dot when its damper is open, its room temperature and its target ("26.7° · set 23°"); and flags only when true: "Thermostat off: …" and "Sensor offline: …" naming the zones ("all zones" when it's all of them), "Price spike pause", "Smart control off", "Supply guard on". The zone climate entities' own temperatures and set points aren't used. Clayr only reads these. Everything but the room temperatures changes `sensor.clayr_screen` (BR-SCR-08). |
| BR-SCR-17 | `clayr.screen_done` (`select`: the highlighted job's place on today's picture, from 0; optional `shown`: the `sensor.clayr_screen` code the screen fetched its picture with) marks that job done through Household Management: `complete_stage` for a staged job (as the card's tick does), otherwise `complete_job`. When `shown` differs from the code now, or `select` is past the last job, it does nothing and says why, so a press never lands on a job the screen didn't show. |
| BR-SCR-10 | The repo has an ESPHome config for the reTerminal E1001 on USB power (`esphome/clayr-screen.yaml`): it fetches the picture from the address in the owner's secrets and shows it, fetches again when `sensor.clayr_screen` changes (at most every 30 seconds) and every 30 minutes. On today a short press of the right white button highlights the next job and the left the one before (wrapping, from `sensor.clayr_screen`'s `jobs`), and the green button calls `clayr.screen_done` for the highlighted job with the code its picture came with, then fetches again; with nothing highlighted, green fetches again. Presses redraw the panel partially; fetches for a change in `sensor.clayr_screen`, the 30-minute fetch and every 30th redraw use a full refresh, to clear ghosting. Holding a white button for a second shows the next or previous day (up to 6 ahead); on another day a short press does the same. The highlight goes after 30 seconds and the screen goes back to today 2 minutes after the last press. The owner turns on "Allow the device to perform Home Assistant actions" for it. |

## Non-functional (NFR)
| ID | Requirement |
|---|---|
| NFR-01 | Everything the card shows from Home Assistant (titles, names, rooms) is escaped, never put in as HTML. |

## Later

From the design (household wiki, Projects › Day planner): the scheduler and the weekly rhythm (phase 2); Next stage, Skip and Timer on the card, and starting a block as a session (phase 3); money, shopping and house (phase 4); getting ready for events (phase 5); Google Calendar output (parked); marking the highlighted job done from the e-paper screen (BR-SCR-09 draws the highlight; the Done itself waits for the owner's OK on how).
