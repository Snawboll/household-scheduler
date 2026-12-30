// Checks the card in Node with jsdom: its pure rules case by case, then the card
// itself rendered against a fake `hass`, with Done and Snooze tapped.
// Usage: node card.js CARD_JS
// Prints one JSON line: {"results": [{"name": ..., "ok": true|false, "error": ...}]}.
const fs = require("fs");
const { JSDOM } = require("jsdom");
const [cardJs] = process.argv.slice(2);

const dom = new JSDOM("<!doctype html><html><body></body></html>", { url: "https://card.test/", runScripts: "outside-only", pretendToBeVisual: true });
const { window } = dom;
window.eval(fs.readFileSync(cardJs, "utf8"));
const Card = window.customElements.get("clayr-card");
const L = Card.logic;

const cases = [];
const check = (name, fn) => cases.push([name, fn]);
const eq = (got, want) => {
  if (JSON.stringify(got) !== JSON.stringify(want)) throw new Error(`got ${JSON.stringify(got)}, want ${JSON.stringify(want)}`);
};
const ok = (cond, msg) => { if (!cond) throw new Error(msg || "not true"); };

const iso = (offset) => {
  const d = new Date();
  d.setDate(d.getDate() + offset);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};
const at = (offset, hour) => {
  const d = new Date();
  d.setDate(d.getDate() + offset);
  d.setHours(hour, 0, 0, 0);
  return d.toISOString();
};
const job = (over) => ({
  entity_id: "sensor.job", id: "j1", name: "Job", kind: "recurring", status: "due", next_due: iso(0), overdue: false,
  every_days: 7, estimate: null, person: null, room: null, routine: false, session: null, stage_count: null, about: false, ...over,
});
const day = (offset, over = {}) => ({
  date: iso(offset), today: offset === 0, weather: null, events: [], todos: [],
  jobs: { groups: [], sessions: [], count: 0, all_about: false },
  summary: { events: 0, jobs: 0, overdue: 0, todos: 0 }, ...over,
});

// ------------------------------------------------------------ rules

check("BR-UI-02 strip marks", () => {
  const d = day(0, { weather: { condition: "sunny", high: 27.6 }, summary: { events: 2, jobs: 3, overdue: 1, todos: 0 } });
  eq(L.stripMarks(d), { events: 2, jobs: 3, overdue: true, weather: "☀️ 28°" });
  eq(L.dayLabel(day(0)).long.startsWith("Today, "), true);
});

check("BR-UI-03 event times", () => {
  const today = iso(0);
  eq(L.eventTime({ all_day: true, first: today, last: today }, today), "All day");
  eq(L.eventTime({ all_day: true, first: iso(-1), last: iso(1) }, today), "All day (continues)");
  const timed = { all_day: false, start: at(0, 9), end: at(0, 10), first: today, last: today, continues: false };
  eq(L.eventTime(timed, today), "9am–10am");
  eq(L.eventTime({ ...timed, last: iso(1) }, today), "from 9am");
  eq(L.eventTime({ ...timed, first: iso(-1), continues: true }, today), "until 10am");
});

check("BR-UI-04 heads up", () => {
  const groups = [{ person: null, name: "Anyone", count: 1, rooms: [{ room: null, jobs: [job({ name: "Bins", overdue: true })] }] }];
  const d = day(0, { jobs: { groups, sessions: [], count: 1 }, todos: [{ title: "Post form", due_date: iso(-2), overdue: true }] });
  eq(L.headsUp(d).items.map((x) => x.kind), ["job", "todo"]);
  eq(L.headsUp({ ...d, today: false }).items, []);
  const many = Array.from({ length: 7 }, (_, i) => job({ name: `J${i}`, overdue: true }));
  const big = day(0, { jobs: { groups: [{ person: null, name: "Anyone", count: 7, rooms: [{ room: null, jobs: many }] }], sessions: [], count: 7 } });
  eq([L.headsUp(big).items.length, L.headsUp(big).more], [5, 2]);
});

check("BR-UI-05 person filter keeps theirs and Anyone's", () => {
  const groups = [{ person: "person.alex" }, { person: "person.sam" }, { person: null }];
  eq(L.filterGroups(groups, "person.alex").map((g) => g.person), ["person.alex", null]);
  eq(L.filterGroups(groups, "all").length, 3);
});

check("BR-UI-06 person line and tiles", () => {
  eq(L.personLine({ name: "Alex", count: 3 }), "Alex · 3 jobs");
  eq(L.personLine({ name: "Sam", count: 1 }), "Sam · 1 job");
  eq(L.tileEdge(job({ overdue: true })), "due overdue");
  eq(L.tileEdge(job({ status: "needed" })), "needed");
  eq(L.tileEdge(job({ about: true })), "soon");
  eq(L.tileEdge(job({ status: "done" })), "soon");
  ok(L.tileStatus(job({ overdue: true, next_due: iso(-3) })).startsWith("Overdue since "), "overdue line");
  eq(L.tileStatus(job({})), "Due");
  eq(L.tileStatus(job({ about: true })), "About due");
  eq(L.tileStatus(job({ status: "needed", kind: "adhoc", raised: at(-3, 9) })), "Raised 3 days ago");
  eq(L.tileStatus(job({ status: "needed", kind: "once", raised: at(0, 1) })), "Added today");
  eq(L.tileStatus(job({ stage_count: 3, stage_number: 2, stage_name: "Put on", status: "in_progress" })), "Put on next (2 of 3)");
  eq(L.tileStatus(job({ timer_started: at(0, 1) })), "⏱ timer running · Due");
});

check("BR-UI-07 routine jobs show together, overdue ones stay in their room", () => {
  const g = { rooms: [
    { room: "Kitchen", jobs: [job({ name: "Dishes", routine: true }), job({ name: "Oven" })] },
    { room: "Laundry", jobs: [job({ name: "Washing", routine: true }), job({ name: "Lint", routine: true, overdue: true })] },
  ] };
  const f = L.foldRoutines(g);
  eq(f.routine.map((j) => j.name), ["Dishes", "Washing"]);
  eq(f.rooms.map((r) => [r.room, r.jobs.map((j) => j.name)]), [["Kitchen", ["Oven"]], ["Laundry", ["Lint"]]]);
});

check("BR-UI-09 Done and Snooze buttons and their actions", () => {
  eq(L.jobActions(job({})), ["done", "snooze"]);
  eq(L.jobActions(job({ about: true })), []);
  eq(L.jobActions(job({ kind: "adhoc", next_due: null, routine: true })), ["done"]);
  eq(L.actionCall("done", { id: "j1" }), { domain: "household_management", service: "complete_job", data: { job: "j1" } });
  eq(L.actionCall("done", { id: "j1", stage_count: 3 }), { domain: "household_management", service: "complete_stage", data: { job: "j1" } });
  eq(L.actionCall("snooze", { id: "j1" }), { domain: "household_management", service: "snooze_job", data: { job: "j1", days: 1 } });
});

check("BR-UI-03 past events, on now, and the now line", () => {
  const ev = (title, s, e) => ({ title, all_day: false, start: s, end: e, first: iso(0), last: iso(0), continues: false });
  const noon = new Date(); noon.setHours(12, 0, 0, 0);
  const d = day(0, { events: [ev("Cleaner", at(0, 9), at(0, 11)), ev("Lunch", at(0, 11), at(0, 13)), ev("Swim", at(0, 15), at(0, 16))] });
  eq(L.timeline(d, noon.getTime()).map((x) => x.kind === "now" ? "now" : `${x.ev.title}:${x.past ? "past" : x.live ? "live" : "later"}`),
    ["Cleaner:past", "Lunch:live", "now", "Swim:later"]);
  const allPast = day(0, { events: [ev("Cleaner", at(0, 9), at(0, 11))] });
  eq(L.timeline(allPast, noon.getTime()).map((x) => x.kind), ["event"]);
  const allLater = day(0, { events: [ev("Swim", at(0, 15), at(0, 16))] });
  eq(L.timeline(allLater, noon.getTime()).map((x) => x.kind), ["event"]);
  eq(L.timeline({ ...d, today: false }, noon.getTime()).filter((x) => x.past || x.kind === "now").length, 0);
});

check("BR-UI-10 a tapped job stays hidden until it changes", () => {
  const j = job({ id: "mop" });
  const days = [day(0, { jobs: { groups: [{ person: null, name: "Anyone", count: 1, rooms: [{ room: null, jobs: [j] }] }], sessions: [] } })];
  const gone = new Map([["mop", { key: L.jobKey(j), at: 1000 }]]);
  eq([...L.pruneGone(gone, days, 2000).keys()], ["mop"]);
  eq([...L.pruneGone(gone, days, 1000 + 30001).keys()], []);
  eq([...L.pruneGone(gone, [day(0)], 2000).keys()], []);
  const changed = [day(0, { jobs: { groups: [{ person: null, name: "Anyone", count: 1, rooms: [{ room: null, jobs: [{ ...j, stage_number: 2 }] }] }], sessions: [] } })];
  eq([...L.pruneGone(gone, changed, 2000).keys()], []);
});

check("BR-UI-11 hourly graph across the whole day", () => {
  eq(L.hourlyGraph([], iso(0)), null);
  const past = [0, 1, 2].map((i) => ({ time: at(0, i), temp: 12 + i, past: true }));
  const ahead = [3, 4, 5, 6].map((i) => ({ time: at(0, i), temp: 14 + i, rain_mm: i === 4 ? 1.5 : 0 }));
  const g = L.hourlyGraph([...past, ...ahead], iso(0));
  eq([g.hi.text, g.lo.text], ["20°", "12°"]);
  eq(g.labels.map((l) => l.text), ["12am", "3am", "6am", "9am", "12pm", "3pm", "6pm", "9pm"]);
  ok(g.labels[0].x === g.left, "the day starts at the left edge");
  eq(g.bars.filter((b) => b.h).length, 1);
  ok(g.pastLine.split(" ").length === 4, "recorded line joins the forecast");
  ok(g.line.split(" ").length === 4, "forecast line");
  ok(g.rain === 1.5, "rain total from the forecast only");
  // Hours late in the day sit on the right even when the forecast starts there.
  const late = L.hourlyGraph([{ time: at(0, 20), temp: 18 }, { time: at(0, 22), temp: 16 }], iso(0));
  ok(late.hi.x > 320 * 0.8, "8pm is near the right");
  eq(late.xAt(new Date(at(1, 1)).getTime()), null);
});

check("BR-UI-12 the Jobs card API is used only at version 1 with openJob", () => {
  const reg = (T) => ({ get: (n) => n === "household-job-tile" ? T : undefined });
  eq(L.jobsApi(reg(undefined)), null);
  eq(L.jobsApi(reg({ apiVersion: 2, openJob() {} })), null);
  eq(L.jobsApi(reg({ apiVersion: 1 })), null);
  const v1 = { apiVersion: 1, openJob() {} };
  eq(L.jobsApi(reg(v1)), v1);
  eq(L.jobsApi(reg({ apiVersion: 1.3, openJob() {} })) !== null, true);
});

check("BR-UI-14 temperature now", () => {
  eq(L.nowLine({ outside: 30.2, inside: 26.6 }), "Now 30° outside, 27° inside");
  eq(L.nowLine({ inside: 21 }), "Now 21° inside");
  eq(L.nowLine({}), "");
});

check("BR-UI-15 later this week lists the coming days' events once", () => {
  const days = [day(0, { events: [{ title: "Today thing" }] }), day(1, { events: [{ title: "Swim" }, { title: "Camp" }] }),
    day(2, { events: [{ title: "Camp", continues: true }, { title: "Dentist" }] })];
  eq(L.laterThisWeek(days, 0).map((x) => x.ev.title), ["Swim", "Camp", "Dentist"]);
  eq(L.laterThisWeek(days, 1).map((x) => x.ev.title), ["Dentist"]);
});

check("BR-UI-16 when a reminder is due", () => {
  eq(L.dueText({ next_due: iso(0), days: 0 }), "due today");
  eq(L.dueText({ next_due: iso(1), days: 1 }), "due tomorrow");
  ok(L.dueText({ next_due: iso(5), days: 5 }).endsWith("(in 5 days)"), "in N days");
  ok(L.dueText({ next_due: iso(-2), days: -2 }).startsWith("was due "), "late");
});

check("BR-UI-17 energy parts", () => {
  eq(L.energyParts({ use_kw: 0.209, solar_kw: 3.619, battery_pct: 22.49, car_plugged: false, car_charging: false }).map((p) => p.text),
    ["Using 0.2 kW", "Solar 3.6 kW", "Battery 22%", "Car not plugged in"]);
  eq(L.energyParts({ car_plugged: true, car_charging: true, car_kw: 7.2 }).map((p) => p.text), ["Car charging 7.2 kW"]);
  eq(L.energyParts({ car_plugged: true, car_charging: false }).map((p) => p.text), ["Car plugged in, not charging"]);
  eq(L.energyParts(null), []);
});

check("BR-UI-18 air con lines", () => {
  const ac = { mode: "Cooling", running: false, calling: false, pause: true, smart_off: false, guard: false, zones: [
    { name: "Hall", open: true, temperature: 26.66, target: 23, thermostat: false, offline: false },
    { name: "Den", open: false, temperature: null, target: 22.5, thermostat: false, offline: true }] };
  const a = L.airConLines(ac);
  eq(a.status, "Cooling · idle, no zone calling");
  eq(a.zones.map((z) => [z.zone.name, z.temps]), [["Hall", "26.7° · set 23°"], ["Den", "set 22.5°"]]);
  eq(a.flags, ["Thermostat off: all zones", "Sensor offline: Den", "Price spike pause"]);
  eq(L.airConLines({ ...ac, running: true }).status, "Cooling · running");
  eq(L.airConLines({ ...ac, mode: "Off" }).status, "Off");
});

check("NFR-01 text is escaped", () => {
  eq(L.esc('<b>"x"</b>'), "&lt;b&gt;&quot;x&quot;&lt;/b&gt;");
});

// ------------------------------------------------------------ the card rendered

const payload = () => ({
  ready: true,
  people: [{ person: "person.alex", name: "Alex" }],
  days: [
    day(0, {
      weather: { condition: "rainy", high: 22, low: 15, rain_mm: 4 },
      events: [{ title: "Swimming", all_day: false, start: at(0, 9), end: at(0, 10), first: iso(0), last: iso(0), continues: false, location: "Pool" }],
      todos: [{ title: "Renew rego", list: "todo.admin", due_date: iso(0), due_time: null, overdue: false }],
      jobs: {
        groups: [
          { person: "person.alex", name: "Alex", count: 1, rooms: [{ room: "Kitchen", jobs: [job({ id: "mop", name: "Mop", entity_id: "sensor.mop", person: "person.alex" })] }] },
          { person: null, name: "Anyone", count: 2, rooms: [{ room: null, jobs: [job({ id: "bins", name: "Bins", routine: true }), job({ id: "x", name: "<img src=x>", overdue: true })] }] },
        ],
        sessions: [], count: 3,
      },
      summary: { events: 1, jobs: 3, overdue: 1, todos: 1 },
    }),
    ...[1, 2, 3, 4, 5, 6].map((i) => day(i)),
  ],
});

const fakeHass = () => {
  const calls = [];
  let push;
  return {
    calls,
    push: (p) => push(p),
    states: { "todo.admin": { attributes: { friendly_name: "Admin" } } },
    connection: {
      subscribeMessage: (cb) => { push = cb; setTimeout(() => cb(payload()), 0); return Promise.resolve(() => {}); },
    },
    callService: (domain, service, data) => { calls.push({ domain, service, data }); return Promise.resolve(); },
  };
};

const tick = () => new Promise((r) => setTimeout(r, 5));

const renderCases = [];
const renderCheck = (name, fn) => renderCases.push([name, fn]);

renderCheck("BR-UI-02/03/06/08 the card shows the week, events, jobs and to-dos", async () => {
  const el = window.document.createElement("clayr-card");
  window.document.body.appendChild(el);
  el.setConfig({});
  const hass = fakeHass();
  el.hass = hass;
  await tick();
  const html = el.shadowRoot.innerHTML;
  ok(el.shadowRoot.querySelectorAll(".day").length === 7, "seven days in the strip");
  ok(html.includes("Swimming") && html.includes("Pool"), "event shown");
  ok(html.includes("Alex · 1 job") && html.includes("Kitchen"), "person and room");
  ok(html.includes("Routines") && html.includes("Bins"), "routine block");
  ok(el.shadowRoot.querySelectorAll(".strip .rt").length === 3, "three job tiles");
  ok(el.shadowRoot.querySelector(".rt.overdue"), "overdue tile edge");
  ok(html.includes("Renew rego") && html.includes("Admin"), "to-do with its list");
  ok(html.includes("Heads up"), "heads up for the overdue job");
  ok(!html.includes("<img src=x>"), "job names are escaped");
  el.remove();
});

renderCheck("BR-UI-09/10 Done and Snooze call the jobs integration and the tile goes at once", async () => {
  const el = window.document.createElement("clayr-card");
  window.document.body.appendChild(el);
  el.setConfig({});
  const hass = fakeHass();
  let release;
  hass.callService = (domain, service, data) => { hass.calls.push({ domain, service, data }); return new Promise((r) => { release = r; }); };
  el.hass = hass;
  await tick();
  el.shadowRoot.querySelector('[data-act="done"][data-job="mop"]').click();
  ok(!el.shadowRoot.querySelector('[data-job="mop"]'), "Mop's tile is gone before the call answers");
  release();
  await tick();
  ok(el.shadowRoot.getElementById("toast").textContent.includes("Done: Mop"), "toast names the job");
  hass.push(payload()); // new days with Mop unchanged: still hidden (under 30 s)
  ok(!el.shadowRoot.querySelector('[data-job="mop"]'), "still hidden while unchanged");
  el.shadowRoot.querySelector('[data-act="snooze"][data-job="bins"]').click();
  release();
  await tick();
  eq(hass.calls, [
    { domain: "household_management", service: "complete_job", data: { job: "mop" } },
    { domain: "household_management", service: "snooze_job", data: { job: "bins", days: 1 } },
  ]);
  el.remove();
});

renderCheck("BR-UI-10 a failed call brings the tile back", async () => {
  const el = window.document.createElement("clayr-card");
  window.document.body.appendChild(el);
  el.setConfig({});
  const hass = fakeHass();
  hass.callService = () => Promise.reject(new Error("nope"));
  el.hass = hass;
  await tick();
  el.shadowRoot.querySelector('[data-act="done"][data-job="mop"]').click();
  await tick();
  ok(el.shadowRoot.querySelector('[data-job="mop"]'), "tile is back");
  ok(el.shadowRoot.getElementById("toast").textContent.includes("Couldn't"), "error shown");
  el.remove();
});

renderCheck("BR-UI-11 the graph shows under the weather", async () => {
  const el = window.document.createElement("clayr-card");
  window.document.body.appendChild(el);
  el.setConfig({});
  const hass = fakeHass();
  const p = payload();
  p.days[0].hourly = [0, 1, 2, 3].map((i) => ({ time: at(0, 18 + i), temp: 20 - i, rain_mm: i ? 0 : 0.5 }));
  hass.connection.subscribeMessage = (cb) => { setTimeout(() => cb(p), 0); return Promise.resolve(() => {}); };
  el.hass = hass;
  await tick();
  ok(el.shadowRoot.querySelector("svg.wxgraph polyline"), "temperature line");
  ok(el.shadowRoot.querySelector("svg.wxgraph rect.rain"), "rain bar");
  el.remove();
});

renderCheck("BR-UI-05 the person filter hides other people's jobs", async () => {
  window.localStorage.clear();
  const el = window.document.createElement("clayr-card");
  window.document.body.appendChild(el);
  el.setConfig({ person: "person.sam" });
  const hass = fakeHass();
  el.hass = hass;
  await tick();
  const html = el.shadowRoot.innerHTML;
  ok(!html.includes("Alex · 1 job") && html.includes("Anyone"), "only Anyone's jobs for Sam");
  el.remove();
});

renderCheck("BR-UI-14/15/16/17/18 the card shows now, later this week, reminders, energy and the air con", async () => {
  const el = window.document.createElement("clayr-card");
  window.document.body.appendChild(el);
  el.setConfig({});
  const hass = fakeHass();
  const p = payload();
  p.days[2].events = [{ title: "Dentist", all_day: false, start: at(2, 9), continues: false }];
  p.reminders = [{ name: "Insurance", next_due: iso(20), days: 20, overdue: false }];
  p.now = { outside: 30.2, inside: 26.6, energy: { use_kw: 0.2, solar_kw: 3.6 },
    air_con: { mode: "Cooling", running: true, zones: [{ name: "Hall", open: true, temperature: 24, target: 23 }] } };
  hass.connection.subscribeMessage = (cb) => { setTimeout(() => cb(p), 0); return Promise.resolve(() => {}); };
  el.hass = hass;
  await tick();
  const html = el.shadowRoot.innerHTML;
  ok(html.includes("Now 30° outside, 27° inside"), "now line");
  ok(html.includes("Later this week") && html.includes("Dentist"), "later this week");
  ok(html.includes("Reminders") && html.includes("Insurance") && html.includes("(in 20 days)"), "reminders");
  ok(html.includes("Energy") && html.includes("Solar 3.6 kW"), "energy");
  ok(html.includes("Air con") && html.includes("Cooling · running") && el.shadowRoot.querySelector(".door.open"), "air con");
  el.shadowRoot.querySelectorAll(".day")[1].click(); // tomorrow: no "now", energy or air con
  const later = el.shadowRoot.innerHTML;
  ok(!later.includes("Now 30°") && !later.includes("Energy") && !later.includes("Air con"), "today only");
  ok(later.includes("Reminders"), "reminders stay");
  el.remove();
});

renderCheck("BR-UI-02 tapping a day shows it", async () => {
  const el = window.document.createElement("clayr-card");
  window.document.body.appendChild(el);
  el.setConfig({});
  el.hass = fakeHass();
  await tick();
  el.shadowRoot.querySelector('[data-day="3"]').click();
  ok(el.shadowRoot.innerHTML.includes("No events") && el.shadowRoot.innerHTML.includes("No jobs"), "empty day shown");
  el.remove();
});

renderCheck("BR-UI-13 without the Jobs card API, tapping a job opens its entity", async () => {
  const el = window.document.createElement("clayr-card");
  window.document.body.appendChild(el);
  el.setConfig({});
  el.hass = fakeHass();
  await tick();
  let opened = null;
  el.addEventListener("hass-more-info", (e) => { opened = e.detail.entityId; });
  el.shadowRoot.querySelector('[data-job-id="mop"]').click();
  await tick();
  eq(opened, "sensor.mop");
  el.remove();
});

// Last, because it defines the Jobs card's tile for the rest of the run.
renderCheck("BR-UI-12/13 with the Jobs card API v1, its tiles and details are used, even when it loads later", async () => {
  const opened = [];
  class FakeTile extends window.HTMLElement {
    static get apiVersion() { return 1; }
    static openJob(hass, id) { opened.push(id); return Promise.resolve(true); }
  }
  // The card is drawn first with its own tiles; the Jobs card's script loads after it.
  const el = window.document.createElement("clayr-card");
  window.document.body.appendChild(el);
  el.setConfig({});
  const hass = fakeHass();
  el.hass = hass;
  await tick();
  ok(!el.shadowRoot.querySelector("household-job-tile"), "own tiles before the Jobs card loads");
  window.customElements.define("household-job-tile", FakeTile);
  await tick();
  const tiles = [...el.shadowRoot.querySelectorAll("household-job-tile")];
  eq(tiles.map((t) => t.getAttribute("job-id")).sort(), ["bins", "mop", "x"]);
  ok(tiles.every((t) => t.hass === hass), "each tile has hass");
  eq(el.shadowRoot.querySelector('household-job-tile[job-id="bins"]').getAttribute("variant"), "routine");
  eq(el.shadowRoot.querySelector('household-job-tile[job-id="mop"]').getAttribute("snooze-days"), "1");
  // The tile's action event hides the job at once, and an error brings it back.
  el.shadowRoot.querySelector('household-job-tile[job-id="mop"]').dispatchEvent(
    new window.CustomEvent("household-job-action", { detail: { job_id: "mop", action: "done", phase: "start" }, bubbles: true, composed: true }));
  ok(!el.shadowRoot.querySelector('household-job-tile[job-id="mop"]'), "hidden on start");
  el.shadowRoot.querySelector('household-job-tile[job-id="bins"]').dispatchEvent(
    new window.CustomEvent("household-job-action", { detail: { job_id: "mop", action: "done", phase: "error" }, bubbles: true, composed: true }));
  ok(el.shadowRoot.querySelector('household-job-tile[job-id="mop"]'), "back after an error");
  // The heads-up line opens the Jobs card's details.
  el.shadowRoot.querySelector('.heads [data-job-id="x"]').click();
  await tick();
  eq(opened, ["x"]);
  el.remove();
});

(async () => {
  const results = [];
  for (const [name, fn] of cases) {
    try { fn(); results.push({ name, ok: true }); } catch (e) { results.push({ name, ok: false, error: String(e.message || e) }); }
  }
  for (const [name, fn] of renderCases) {
    try { await fn(); results.push({ name, ok: true }); } catch (e) { results.push({ name, ok: false, error: String(e.stack || e) }); }
  }
  console.log(JSON.stringify({ results }));
  process.exit(0);
})();
