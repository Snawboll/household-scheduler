# Working on this repo

Clayr, a Home Assistant custom integration (`custom_components/clayr`) with its own dashboard card: a
day planner that reads the household's other integrations and shows today and the next 6 days. This repo
is public: no household details (real names, rooms, jobs, calendars, money) in code, tests, docs or commit
messages. Tests use `person.alex` and `person.sam` and made-up jobs.

## The spec comes first

- `docs/REQUIREMENTS.md` is the one spec, of current behaviour. Read the requirements you're touching
  before changing code.
- Before building, say back what you understood the change to be, in the spec's terms, and get an OK.
  Ask when a request could mean two things; don't guess.
- Change the requirement in place in the same commit as the code. No "from 0.x" notes; IDs are never
  reused (retire one by deleting its row).
- Name the IDs a test checks in a comment or case name (`# BR-JOB-04`). `tests/test_traceability.py`
  fails if a requirement has no test and no reason in its `NOT_TESTED`.

## Clayr only reads

- It reads other integrations through their entities, attributes and read-only actions
  (`calendar.get_events`, `todo.get_items`, `weather.get_forecasts`). Never import another
  integration's code, and never call an action that changes anything from the integration (BR-READ-01).
- The card's Done and Snooze buttons and `clayr.screen_done` (the e-paper screen's green button) are the
  exceptions, and they call Household Management's own actions (`complete_job`, `complete_stage`,
  `snooze_job`). Anything new that changes something needs its own requirement and the owner's OK.
- The Jobs card is used only through its versioned card API (`docs/JOBS_CARD_API.md`): the
  `household-job-tile` element, `openJob` and the `household-job-action` event, at API version 1. Never
  reach into its internals (private methods, styles, its websocket data). Without the API, or at another
  major version, Clayr falls back to its own tiles; keep that fallback working and tested.
- A source that's missing or fails is left out, never fatal (BR-READ-03).

## Layout

| File | What's in it |
|---|---|
| `model.py` | Every rule, in plain Python with no HA imports: parsing jobs, events, to-dos and the forecast, which day each goes on, grouping. Most tests are here (`tests/test_model.py`). |
| `sources.py` | The readers: HA states and read-only actions in, plain dicts out. |
| `planner.py` | Keeps what's slow to read (calendars, to-dos, forecast), refreshes it, builds days on request, and tells listeners when they change. |
| `helpers.py` | Finding the planner, and the listener registry (it outlives a reload, so the card stays subscribed). |
| `render.py` | The e-paper screen's picture of a day (Pillow, no HA imports). `tests/test_render.py`. |
| `screen.py` | Serves that picture at `/api/clayr/screen/<key>.png` (local network only) and the screen key. |
| `esphome/clayr-screen.yaml` | ESPHome config for the reTerminal E1001 that shows the picture. |
| `services.py` | `clayr.get_day`, and `clayr.screen_done` for the screen's green button. `websocket.py` the card's `clayr/subscribe`. `sensor.py` `sensor.clayr_today`. |
| `config_flow.py` | Setup and Configure: one page, everything kept in the entry's options. |
| `frontend.py` | Serves the card and keeps one dashboard resource for it, with the version in the URL. |
| `www/clayr-card.js` | The card: one web component, no build step. Its rules are pure functions near the top, exposed as `customElements.get("clayr-card").logic`. |
| `tests/e2e/card.js` | The card's rules case by case, and the card rendered in jsdom against a fake `hass` (`tests/test_card.py` runs it). |

## Checks

```sh
npm install --no-save jsdom             # once, for the card tests
pytest -q -W error::DeprecationWarning  # everything; card tests skip without Node and jsdom
ruff check custom_components tests
```

## Releasing

1. Bump `version` in `manifest.json` and `VERSION` in the card to the same number.
2. Commit, push the branch, then fast-forward `main` to it and push.
3. Installing it on the household's HA (HACS download, restart, check the card resource has `?v=<version>`
   and the log is clean) is done only when the owner asks.

## Rules

- No pull requests unless asked.
- Days are built fresh from states each time; only calendars, to-dos and the forecast are cached.
- Keep the card's output escaped (`esc`): titles and names come from other people's calendars and lists.
