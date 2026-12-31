# Clayr day planner: requirements

This is the one spec. It describes how the integration and its card behave **now**. When behaviour changes, change the requirement here in the same commit: don't add "from version x" notes. Why things are the way they are lives in the commit history.

Everything here is built. Ideas not built yet are under **Later** at the end.

Each ID is either referenced by a test (in `tests/`) or listed in `tests/test_traceability.py` with the reason it isn't tested; that test fails if an ID is neither, or if a test names an ID that isn't here. IDs are never reused; gaps in the numbers are retired IDs.

## Reading other integrations (BR-READ)
| ID | Requirement |
|---|---|
| BR-READ-01 | Clayr only reads. It uses entities, their attributes and read-only actions (`calendar.get_events`, `todo.get_items`, `weather.get_forecasts`), imports no code from another integration and calls no action that changes anything. The card's Done and Snooze buttons (BR-UI-09) are the only way anything changes, and they call the jobs integration's own actions. |
| BR-READ-02 | Calendars, to-do lists and the forecast are read when Clayr starts (once Home Assistant has finished starting, when it's starting), every 5 minutes, at local midnight, and about a second after a chosen calendar, to-do list or weather entity changes. Jobs, sessions and people are read from their states each time a day is built, and a change to any of them sends new days to the card and the sensor within a fraction of a second. |
| BR-READ-03 | A source that fails or isn't there (its action missing, an error) is left out and logged as a warning; everything else still shows. |

## Setup (BR-SET)
| ID | Requirement |
|---|---|
| BR-SET-01 | Clayr is set up once, from the UI (Settings › Devices & services › Add integration › Clayr day planner). Setup picks the calendars, the to-do lists, the weather entity, the people (in the order their jobs show), an inside temperature sensor (BR-SCR-13), the air con layout (BR-SCR-16) and the energy entities (BR-SCR-15). Each can be left empty. Jobs and sessions from Household Management are found by themselves. Nothing about a household is in the code. |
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
| BR-OUT-02 | The websocket command `clayr/subscribe` sends the 7 days and the setup's people straight away and again whenever they change. It keeps working after Configure reloads the planner. Each message also has the reminders (BR-SCR-11) and the temperatures, air con and energy now (BR-SCR-13, BR-SCR-15, BR-SCR-16), and it's sent again every minute so those stay current. |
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
| BR-UI-14 | On today, under the day's title, the temperature now (BR-SCR-13): "Now 30° outside, 27° inside". |
| BR-UI-15 | After the day's events, **Later this week** lists the events of the days after the one shown, up to the sixth day ahead: the weekday and date, the start time for a timed event, and the title. An event is listed once, on its first day. |
| BR-UI-16 | **Reminders** lists the jobs whose remind-ahead time has come (BR-SCR-11) with when each is due, a late one in the error colour, or "No reminders coming up". It shows on every day. |
| BR-UI-17 | On today, **Energy** shows energy now (BR-SCR-15), two to a row, each with an icon. |
| BR-UI-18 | On today, **Air con** shows the air con (BR-SCR-16): the status line, each zone with a dot (filled in the theme's colour when open), its room temperature and target, and the flags. Reminders, Energy and Air con sit side by side where the card is wide enough. |
| BR-UI-10 | A tapped job's tile goes at once, without waiting for Home Assistant. It stays hidden until new days show the job changed, or 30 seconds pass; if the call fails it comes straight back. |
| BR-UI-11 | Under the day's weather, a small graph shows the day's hours across the whole day, midnight to midnight, wherever the forecast or the record starts: the temperature as a line with the day's high and low marked (on today, the hours already past from the record, BR-WX-03, in grey, with the past shaded and a line at the current time), rain from the forecast as bars, and an hour label every 3 hours. A day with fewer than two hours known has no graph. |

## E-paper screen (BR-SCR)

| ID | Requirement |
|---|---|
| BR-SCR-01 | Clayr draws one day as an 800x480 PNG picture for a 7.5" e-paper screen, in DejaVu Sans and DejaVu Sans Bold (shipped with Clayr, cut to Latin letters, with their Bitstream Vera licence; Pillow's own font if they can't be loaded), each drawn at 0.92 of its designed size. 20 px margins: the week along the top (BR-SCR-12), then two halves with no line under the week or between them. The left half has the weekday large with the date under it in full ("Thursday", "31 December", the month shortened only when it doesn't fit), the day's events (BR-SCR-05), a 1 px line, and the coming days' events (BR-SCR-14). The right half has the weather (BR-SCR-19), the black bar when it applies (BR-SCR-20), the day's temperatures (BR-SCR-03), and the next reminders at the bottom under a 1 px line (BR-SCR-11). The day and the weather sit evenly between the week and what's below them. Jobs and to-dos aren't on the screen; the card keeps them. |
| BR-SCR-02 | Every pixel is black or white, because ESPHome drives the reTerminal E1001's panel in black and white only. Text isn't anti-aliased, and the weather drawings are drawn large, scaled down and cut to black and white. The screen makes its black background by inverting the picture (BR-SCR-10). |
| BR-SCR-03 | In the right half, under the weather (and the black bar when there is one), the day's temperatures across the whole day, midnight to midnight, with labels at 12am, 6am, 12pm and 6pm and no axis line or ticks. It reaches down to the reminders' line, or near the bottom when there are none. The hours with any rain are shaded under the line. On today the hours gone (recorded, BR-WX-03) are a thin 1 px line and the hours ahead a thick one, with a dot at now labelled "Now 26°" (the outside temperature now, BR-SCR-13, or the line's own value without it), placed near the dot where it clears the line; on other days the whole line is thick and there's no dot. With no hours, it's left out. |
| BR-SCR-05 | Under the date, the day shown's events: all-day ones first and timed ones by start, each with its start time small and bold in a column on the left ("all day" in words, regular weight) and its name in regular weight; the times sit in the middle of their row. On today an event that has ended is struck through. With none, "Nothing on today" (on today) or "Nothing on". Names too long are cut with "…". Four rows at most: with more than four events, three show and the fourth row says "+N more". |
| BR-SCR-06 | The picture is served at `/api/clayr/screen/<key>.png` without signing in. The key is long and random, made at the first setup and kept in the config entry; Configure shows the full local address and can make a new key, which stops the old address working. A wrong key gets 404. The picture is served only to the local network: a request through Home Assistant Cloud or from outside the local network gets 403. |
| BR-SCR-07 | `?day=0` to `?day=6` picks today or a day ahead (anything else gets 400); `?battery=0..100`, which the screen sends, is checked but not drawn. |
| BR-SCR-08 | `sensor.clayr_screen` (diagnostic) holds a short code that changes whenever anything today's picture shows changes: the days' dates, weather, hours and events, the reminders and the temperature now (to the whole degree, BR-SCR-13). Jobs, to-dos, the air con and energy aren't on the screen, so changes to them don't change the code and the screen doesn't redraw for them. |
| BR-SCR-11 | At the bottom of the right half, under a 1 px line and with one bell to their left, the next two **reminders** by due date, whoever they're for: each job with a remind-ahead time (Household Management's `lead_days`, days before it's due) whose time has come, from that many days before its due date, late ones included. A repeating job is judged on its due date alone, whatever its status says (Household Management reads "done" from Done until a few days before it's due, and Done moves the due date on, which ends the reminder); its window is at most half its repeat interval, so Done never brings it straight back. A once-off job shows until it's done. The card's Reminders list (BR-UI-16) uses the same list. Each shows the job's own name, and at the right edge, smaller and in the middle of the row, the name of its next-time person or else its owner. No dates. With none, there's no line and nothing is shown, and the graph takes the space. They're never dropped for events. `lead_days` is read once Household Management's integration API lists it; until then no job has one. |
| BR-SCR-12 | Along the top, the 7 days (today and the next 6): the weekday and date ("Thu 31", "Fri 1"), a drawing of the weather and the day's top temperature (BR-SCR-19), or "–" with no forecast. Only the day shown is filled black, with white text; the others have no box. |
| BR-SCR-13 | The temperature now: outside from the weather entity's current temperature and inside from the sensor chosen in setup, each left out when it isn't there. The screen shows the outside one on the graph's dot (BR-SCR-03); the card shows both (BR-UI-14). A change to either changes `sensor.clayr_screen` (BR-SCR-08) only when it changes the whole degree. |
| BR-SCR-14 | Under the line below the day shown's events, the days after it that have events, up to the sixth day ahead: the day's name in bold ("Mon") once, then its events in regular weight, the start time small and bold at the right edge (in the middle of the row) for a timed one and nothing for an all-day one, with a small gap between days. An event is listed once, on its first day. Names too long are cut with "…". Rows go on as long as they fit; when they don't all fit, the last row at the left edge says "+N more" for the rest. |
| BR-SCR-15 | Energy now, for the card (BR-UI-17), from entities chosen in setup, each left out when not chosen or not available: the power the house is using and solar power in kW ("Using 0.2 kW", "Solar 3.6 kW"), the home battery's level ("Battery 22%"), and the car charger: "Car charging" (with its power when chosen), "Car plugged in, not charging" or "Car not plugged in". Clayr only reads them. It isn't drawn on the screen. |
| BR-SCR-16 | The air con, for the card (BR-UI-18), when setup has an air con layout: a ducted unit with zones, described as YAML naming its entities (all optional): `mode` (the master AC mode, such as Heating/Cooling/Off), `unit` (the unit's climate entity, on = running), `smart`, `guard` and `pause` (on/off entities for smart control, a supply air guard and a price pause), and `zones`, each with `name`, `damper` (its climate entity: anything but off is open), `temperature` (the room sensor), `target`, `thermostat` and `wants` (on when the zone wants air con). It gives a status line ("Cooling · running", "Cooling · idle" when a zone wants air con, "Cooling · idle, no zone calling", "Off"); a line per zone (up to four) with whether its damper is open, its room temperature and its target ("26.7° · set 23°"); and flags only when true: "Thermostat off: …" and "Sensor offline: …" naming the zones ("all zones" when it's all of them), "Price spike pause", "Smart control off", "Supply guard on". The zone climate entities' own temperatures and set points aren't used. Clayr only reads these. It isn't drawn on the screen. |
| BR-SCR-19 | At the top of the right half, the day's weather: a drawing of the condition, the day's top temperature large, and beside it "top" with "low 17°" under it. The top and low are the forecast's high and low or what the day's hours reach (recorded or forecast), whichever goes further, so the headline, the tile and the graph agree. Below zero shows a true minus sign ("−2°"). A day with no forecast says "No forecast". The sizes and positions are constants in `render.py`. |
| BR-SCR-20 | Under the weather, a black bar the width of the right half with white text in its middle when the weather will change in a way you wouldn't guess by looking out, from the hourly forecast between 6am and 10pm; one at most, in this order. Storms: any hour ahead with storms, "Storms from 5pm". Rain coming: dry now (the first hour looked at) and a later hour with 0.5 mm or more, "Rain from 4pm". Rain clearing: wet now and dry for the rest, "Rain until 2pm". Cool change: a drop of 8° or more within two hours, "Drops to 19° at 3pm". Lighter rain only shades the graph, and rain all the way through gets no bar. On today it looks from now on; on other days at the whole day, from 6am. With no hours there's no bar, and the graph moves up into its place. |
| BR-SCR-10 | The repo has an ESPHome config for the reTerminal E1001 (`esphome/clayr-screen.yaml`): it fetches the picture from the address in the owner's secrets and shows it and, while awake (BR-SCR-18), fetches again when `sensor.clayr_screen` changes (at most every 30 seconds) and every 30 minutes. The white buttons show the previous and next day (today up to 6 ahead); quick presses land on the last day pressed with one redraw, and the screen goes back to today 2 minutes after the last press. The green button switches between a white background with black text (as Clayr draws it, the first setting) and the reverse, redrawing the picture it holds; the choice survives a restart. Day changes redraw the panel partially; fetches for a change in `sensor.clayr_screen`, the 30-minute fetch, the colour switch and every 30th redraw use a full refresh, to clear ghosting. It reports the battery voltage and an estimated battery percentage. A button press gives a short beep (a setting turns it off). While awake after a press it keeps the days either side of the one shown ready, so the next press needs only the redraw; a change in `sensor.clayr_screen` makes the kept days stale. |
| BR-SCR-18 | Battery mode, in the same ESPHome config: the screen sleeps between updates and wakes on the clock, every 30 minutes from 6am to 10pm and then once at 6am (all three are settings), or on any button. A clock wake fetches, draws with a full refresh and sleeps. The press that wakes it does its job (right shows tomorrow, left today, green switches the colours) and it stays awake 2 minutes after the last press, then goes back to today and sleeps. It turns the battery measurement off before sleeping, and keeps the colour choice through sleep. It stays awake while `input_boolean.dark_mirror_stay_awake` is on, which it reads on every wake, for USB power or an update over Wi-Fi; the board has no known pin that shows USB power. When the battery is at or below 10% on two wakes in a row, it shows a full-screen "Charge me" with the battery level in place of the day and wakes only every 2 hours to check, until the battery is back at 20% or more (all three are settings); a button press still shows the day. An action, `test_charge_screen`, shows the charge screen for 15 seconds and then the day. |

## Non-functional (NFR)
| ID | Requirement |
|---|---|
| NFR-01 | Everything the card shows from Home Assistant (titles, names, rooms) is escaped, never put in as HTML. |

## Later

From the design (household wiki, Projects › Day planner): the scheduler and the weekly rhythm (phase 2); Next stage, Skip and Timer on the card, and starting a block as a session (phase 3); money, shopping and house (phase 4); getting ready for events (phase 5); Google Calendar output (parked).
