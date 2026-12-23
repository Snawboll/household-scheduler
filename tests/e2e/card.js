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

check("BR-UI-06 person line and job detail", () => {
  eq(L.personLine({ name: "Alex", count: 3 }), "Alex · 3 jobs");
  eq(L.personLine({ name: "Sam", count: 1 }), "Sam · 1 job");
  eq(L.jobDetail(job({ estimate: 20, overdue: true })), "20 min · overdue");
  eq(L.jobDetail(job({ estimate: null, about: true, status: "soon" })), "about");
  eq(L.jobDetail(job({ stage_count: 3, stage_number: 2, stage_name: "Put on", status: "in_progress" })), "Put on (2 of 3)");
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
  eq(L.actionCall("snooze", { id: "j1" }), { domain: "household_management", service: "snooze_job", data: { job: "j1", days: 1 } });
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
  ok(html.includes("Routine") && html.includes("Bins"), "routine block");
  ok(html.includes("Renew rego") && html.includes("Admin"), "to-do with its list");
  ok(html.includes("Heads up"), "heads up for the overdue job");
  ok(!html.includes("<img src=x>"), "job names are escaped");
  el.remove();
});

renderCheck("BR-UI-09 Done and Snooze call the jobs integration", async () => {
  const el = window.document.createElement("clayr-card");
  window.document.body.appendChild(el);
  el.setConfig({});
  const hass = fakeHass();
  el.hass = hass;
  await tick();
  el.shadowRoot.querySelector('[data-act="done"][data-job="mop"]').click();
  await tick();
  el.shadowRoot.querySelector('[data-act="snooze"][data-job="mop"]').click();
  await tick();
  eq(hass.calls, [
    { domain: "household_management", service: "complete_job", data: { job: "mop" } },
    { domain: "household_management", service: "snooze_job", data: { job: "mop", days: 1 } },
  ]);
  ok(el.shadowRoot.getElementById("toast").textContent.includes("Mop"), "toast names the job");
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
