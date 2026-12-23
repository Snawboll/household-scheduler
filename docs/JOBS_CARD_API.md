# Household Management card API, version 1

The small, stable piece of the Household Management dashboard card that other cards (Clayr first) may
use. Clayr uses only what is written here (BR-UI-12/13). Anything else in the Jobs card is internal and
may change at any time.

The master copy is Household Management's `docs/CARD_API.md` (version 1 shipped in its 0.28.0); this
copy says what Clayr expects of it. Where they differ, the master copy wins and this one is fixed.
Clayr also reads Household Management's entities only as its `docs/INTEGRATION_API.md` (v1) says.

## What's offered

The Jobs card's script (`/household_management/household-management-card.js`, loaded on every
dashboard by Household Management) also defines:

### `<household-job-tile>`

One job, drawn exactly as the Jobs tab draws it, kept live from Household Management's own data.

| Part | Meaning |
|---|---|
| `static apiVersion` | `1`. A change that could break a user of this contract raises it to `2`. Additions that can't break one (a new optional attribute, a new event field) keep `1`. |
| `.hass` (property) | Home Assistant's `hass` object. Set it before or after the attributes; set it again when it changes. |
| `job-id` (attribute) | The job's id: the `job_id` attribute of its `sensor.<job>`. |
| `variant` (attribute, optional) | `routine`: the lighter outlined tile used for routines. |
| `actions` (attribute, optional) | Space-separated extra buttons beside the tick. Version 1 knows `snooze`. Unknown words are ignored. |
| `snooze-days` (attribute, optional) | Days the Snooze button snoozes by, 1 to 30. Default 3, as on the Jobs card. |
| `missing` (attribute, set by the tile) | Present while the job can't be found (not loaded yet, or deleted). The tile then draws nothing. |

Behaviour:

- Tapping the name opens the job's details sheet, the same sheet the Jobs tab opens, with Edit and the
  rest of its actions.
- The tick does what the Jobs tab's tick does (completes the job, or ticks the current stage of a staged
  job), with the same message and Undo. **Raise** shows on an idle ad hoc job, as on the Jobs tab.
- Snooze (when asked for) shows only on a job with a due date, as a round button left of the tick, and
  calls `household_management.snooze_job` with `snooze-days`.
- A staged job's stage opens its checklist, as on the Jobs tab.
- Sheets and messages are drawn once per page at the top of the document, so a card that clips its
  content can't cut them off.
- Every action fires a `household-job-action` event from the tile, `bubbles: true, composed: true`, with
  `detail: { job_id, action, phase }`: `action` is `done`, `stage`, `raise` or `snooze`; `phase` is
  `start` when the tap is taken, then `done` or `error` when Home Assistant answers.
- Many tiles on one page share one subscription to Household Management.

### `HouseholdJobTile.openJob(hass, jobId)` (static)

Opens that job's details sheet on the current page, as the Jobs tab does. Resolves to `true` once open,
or `false` if there's no such job. Usable without any tile on the page.

## How Clayr uses it

```js
const T = customElements.get("household-job-tile");
const ok = T && Math.floor(Number(T.apiVersion)) === 1 && typeof T.openJob === "function";
```

If `ok`, Clayr renders `<household-job-tile job-id="…" variant="routine" actions="snooze" snooze-days="1">`
for each job on its day and calls `T.openJob(hass, id)` when a job is tapped elsewhere (the heads-up
line). If not, it draws its own tile and opens the job's entity details. Clayr never reads the Jobs
card's internal methods, styles or data.
