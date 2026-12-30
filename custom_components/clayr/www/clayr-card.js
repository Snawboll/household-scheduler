/*
 * Clayr day planner card: a week strip of today and the next 6 days, and the
 * chosen day top to bottom: heads up (today), the timeline of events, jobs
 * (open sessions, then routine and scheduled jobs by person and room), and
 * to-dos due.
 *
 * Clayr reads only (BR-READ-01): the card subscribes to `clayr/subscribe`.
 * The one thing it changes is a job, when someone taps Done or Snooze on it,
 * and then only through the jobs integration's own actions (BR-UI-09).
 *
 * Jobs (BR-UI-12/13): where the Household Management card offers its card API v1
 * (<household-job-tile>, openJob, the household-job-action event), Clayr shows that
 * card's own tile and details sheet and uses nothing else of it. Without it, or at
 * another API version, Clayr draws its own tiles and opens the job's entity details.
 *
 * Options: `person: person.x` starts filtered to that person; `title`.
 * Plain web component, no build step and no external imports. The rules for
 * what shows where are pure functions near the top, exposed as
 * `customElements.get("clayr-card").logic` for tests/e2e/logic.js.
 */

const VERSION = "0.4.11";
const DOMAIN = "clayr";
const FILTER_KEY = "clayr-card:filter"; // BR-UI-05: per browser
const HEADS_UP_MAX = 5; // BR-UI-04
const JOBS_DOMAIN = "household_management";
// BR-UI-12: Household Management's card API. Clayr uses only this public piece of the Jobs
// card: the <household-job-tile> element, its static openJob(hass, jobId) and its
// "household-job-action" event, at API version 1. Anything else falls back to Clayr's own.
const JOBS_TILE = "household-job-tile";
const JOBS_API = 1;
const jobsApi = (registry = globalThis.customElements) => {
  const T = registry?.get(JOBS_TILE);
  return T && Math.floor(Number(T.apiVersion)) === JOBS_API && typeof T.openJob === "function" ? T : null;
};
const SNOOZE_DAYS = 1; // BR-UI-09: Snooze moves a job to tomorrow

// ------------------------------------------------------------ pure rules

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

// 45 -> "45 min", 70 -> "1 h 10 min", 120 -> "2 h".
const duration = (minutes) => {
  const m = Math.round(minutes || 0);
  const h = Math.floor(m / 60), r = m % 60;
  return h ? (r ? `${h} h ${r} min` : `${h} h`) : `${r} min`;
};

// A local date from "YYYY-MM-DD" (not UTC midnight, which is the day before here).
const localDate = (iso) => {
  const [y, mo, d] = iso.split("-").map(Number);
  return new Date(y, mo - 1, d);
};

const WEATHER = {
  "clear-night": "🌙", cloudy: "☁️", exceptional: "⚠️", fog: "🌫️", hail: "🌨️", lightning: "🌩️",
  "lightning-rainy": "⛈️", partlycloudy: "⛅", pouring: "🌧️", rainy: "🌦️", snowy: "❄️", "snowy-rainy": "🌨️",
  sunny: "☀️", windy: "💨", "windy-variant": "💨",
};
const weatherEmoji = (condition) => WEATHER[condition] || "";

// BR-UI-02: a day's label in the strip and its header.
const dayLabel = (day) => {
  const d = localDate(day.date);
  const weekday = d.toLocaleDateString("en-AU", { weekday: "short" });
  return { weekday, number: d.getDate(), long: `${day.today ? "Today, " : ""}${d.toLocaleDateString("en-AU", { weekday: "long", day: "numeric", month: "short" })}` };
};

// BR-UI-02: the week strip's marks for one day.
const stripMarks = (day) => {
  const s = day.summary;
  return {
    events: s.events,
    jobs: s.jobs,
    overdue: s.overdue > 0,
    weather: day.weather ? `${weatherEmoji(day.weather.condition)}${day.weather.high != null ? ` ${Math.round(day.weather.high)}°` : ""}` : "",
  };
};

const clock = (iso) => {
  const d = new Date(iso);
  return d.toLocaleTimeString("en-AU", { hour: "numeric", minute: d.getMinutes() ? "2-digit" : undefined }).replace(/\s/g, "").toLowerCase();
};

// BR-UI-03: "All day", "9am–10:30am", "from 8pm" (continues past the day), "until 11am" (started before it).
const eventTime = (ev, dayIso) => {
  if (ev.all_day) return ev.first !== ev.last ? `All day (${ev.first === dayIso ? "starts" : ev.last === dayIso ? "ends" : "continues"})` : "All day";
  const endsLater = ev.last !== dayIso;
  if (ev.continues && endsLater) return "All day (continues)";
  if (ev.continues) return `until ${clock(ev.end)}`;
  if (endsLater) return `from ${clock(ev.start)}`;
  return ev.end && ev.end !== ev.start ? `${clock(ev.start)}–${clock(ev.end)}` : clock(ev.start);
};

// BR-UI-06: "Alex · 3 jobs".
const personLine = (group) => `${group.name} · ${group.count} job${group.count === 1 ? "" : "s"}`;

// BR-UI-07: a person's routine jobs show together first, one short line each; the rest by room.
const foldRoutines = (group) => {
  const routine = [];
  const rooms = [];
  for (const room of group.rooms) {
    const rest = room.jobs.filter((j) => {
      if (j.routine && !j.overdue) { routine.push(j); return false; }
      return true;
    });
    if (rest.length) rooms.push({ room: room.room, jobs: rest });
  }
  return { routine, rooms };
};

// BR-UI-05: a person filter keeps that person's jobs and Anyone's; everything else stays.
const filterGroups = (groups, person) => (!person || person === "all")
  ? groups
  : groups.filter((g) => g.person === person || g.person === null);

// BR-UI-04: today's heads up: overdue jobs, then overdue to-dos, at most five lines.
const headsUp = (day) => {
  if (!day.today) return { items: [], more: 0 };
  const items = [];
  for (const g of day.jobs.groups) for (const r of g.rooms) for (const j of r.jobs) if (j.overdue) items.push({ kind: "job", text: `${j.name} is overdue`, job: j });
  for (const t of day.todos) if (t.overdue) items.push({ kind: "todo", text: `${t.title} was due ${localDate(t.due_date).toLocaleDateString("en-AU", { weekday: "short", day: "numeric", month: "short" })}` });
  return { items: items.slice(0, HEADS_UP_MAX), more: Math.max(0, items.length - HEADS_UP_MAX) };
};

const shortDay = (iso) => localDate(iso).toLocaleDateString("en-AU", { weekday: "short", day: "numeric", month: "short" });
const daysSince = (iso) => {
  if (!iso) return null;
  const d = new Date(iso), n = new Date();
  return Math.round((new Date(n.getFullYear(), n.getMonth(), n.getDate()) - new Date(d.getFullYear(), d.getMonth(), d.getDate())) / 86400000);
};
const agoText = (n) => n === 0 ? "today" : n === 1 ? "yesterday" : `${n} days ago`;

// BR-UI-06: a tile's coloured left edge, as on the Jobs card: red overdue, amber due or in
// progress, blue needed, faint amber for a worked-out repeat or one due on a later day.
const tileEdge = (job) => job.about ? "soon" : job.overdue ? "due overdue"
  : (job.status === "done" || job.status === "soon" || job.status === "idle") ? "soon" : job.status;

// BR-UI-06: a tile's one status line: when, then the stage, then a running timer.
const tileStatus = (job) => {
  const parts = [];
  if (job.timer_started) parts.push("⏱ timer running");
  if (job.about) parts.push("About due");
  else if (job.overdue) parts.push(job.next_due ? `Overdue since ${shortDay(job.next_due)}` : "Overdue");
  else if (job.status === "needed") {
    const n = daysSince(job.raised);
    parts.push(n === null ? "Needed" : `${job.kind === "once" ? "Added" : "Raised"} ${agoText(n)}`);
  } else if (job.status !== "in_progress") parts.push("Due");
  if (job.stage_count) parts.push(`${job.stage_name}${job.status === "in_progress" ? " next" : ""} (${job.stage_number} of ${job.stage_count})`);
  return parts.join(" · ");
};

// BR-UI-09: which buttons a job's tile has. None on a worked-out ("about") repeat, which
// isn't a real due date yet; Snooze only where the job has a due date to move.
const jobActions = (job) => {
  if (job.about) return [];
  const acts = ["done"];
  if (job.next_due || job.kind === "recurring") acts.push("snooze");
  return acts;
};

// BR-UI-09: the jobs integration's action for a button. As on the Jobs card, the tick on a
// staged job ticks its current stage; the last stage completes the job.
const actionCall = (act, job) => act === "done"
  ? { domain: JOBS_DOMAIN, service: job.stage_count ? "complete_stage" : "complete_job", data: { job: job.id } }
  : { domain: JOBS_DOMAIN, service: "snooze_job", data: { job: job.id, days: SNOOZE_DAYS } };

// BR-UI-10: a tapped job hides at once and stays hidden until new days show it changed
// (or GONE_MS pass), so the card doesn't wait for Home Assistant to answer.
const GONE_MS = 30000;
const jobKey = (job) => [job.status, job.next_due, job.stage_number, job.overdue].join("|");
const findJob = (days, id) => {
  for (const d of days || []) {
    for (const g of d.jobs.groups) for (const r of g.rooms) for (const j of r.jobs) if (j.id === id && !j.about) return j;
    for (const s of d.jobs.sessions || []) for (const j of s.jobs) if (j.id === id) return j;
  }
  return null;
};
const pruneGone = (gone, days, now) => {
  const out = new Map();
  for (const [id, g] of gone) {
    const j = findJob(days, id);
    if (j && jobKey(j) === g.key && now - g.at < GONE_MS) out.set(id, g);
  }
  return out;
};

// BR-UI-03: a day's timed events in order, each marked past (ended) or on now, with the
// "now" line before the first event still to come, only when an earlier event sits above it.
const timeline = (day, now = Date.now()) => {
  const timed = day.events.filter((e) => !(e.all_day || (e.continues && e.last !== day.date)));
  const out = [];
  let marked = !day.today, before = false;
  for (const ev of timed) {
    const start = ev.start ? new Date(ev.start).getTime() : null;
    const end = ev.end ? new Date(ev.end).getTime() : start;
    const past = day.today && end !== null && end <= now;
    const live = day.today && !past && start !== null && start <= now;
    if (!marked && start !== null && start > now) {
      if (before) out.push({ kind: "now" });
      marked = true;
    }
    out.push({ kind: "event", ev, past, live });
    before = true;
  }
  return out;
};

// BR-UI-11: the day's hours as a graph across the whole day, midnight to midnight: the
// temperature as a line (hours already past, from the record, in grey), rain as bars, an hour
// label every 3 hours, in an SVG viewBox of w by h.
const HOUR = 3600000;
const hourlyGraph = (hours, dayIso, w = 320, h = 110) => {
  const pts = (hours || []).filter((x) => x.temp != null).map((x) => ({ ...x, ms: new Date(x.time).getTime() }));
  if (pts.length < 2) return null;
  const top = 16, base = h - 18, left = 14, right = w - 10; // room for the first and last labels
  const day0 = localDate(dayIso).getTime();
  const span = 24 * HOUR;
  const x = (ms) => left + Math.min(1, Math.max(0, (ms - day0) / span)) * (right - left);
  const temps = pts.map((p) => p.temp);
  const lo = Math.floor(Math.min(...temps)), hi = Math.ceil(Math.max(...temps));
  const yT = (t) => top + (base - top - 22) * (1 - (t - lo) / Math.max(1, hi - lo));
  const slot = (right - left) / 24;
  const maxRain = Math.max(2, ...pts.map((p) => p.rain_mm || 0));
  const bars = pts.filter((p) => !p.past).map((p) => {
    const mm = p.rain_mm || 0;
    const bh = mm ? Math.max(2, (mm / maxRain) * 22) : 0;
    return { x: x(p.ms) - slot * 0.35, y: base - bh, w: slot * 0.7, h: bh, mm };
  });
  const line = (list) => list.map((p) => `${x(p.ms).toFixed(1)},${yT(p.temp).toFixed(1)}`).join(" ");
  const past = pts.filter((p) => p.past), ahead = pts.filter((p) => !p.past);
  const labels = [0, 3, 6, 9, 12, 15, 18, 21].map((hr) => {
    const d = new Date(day0 + hr * HOUR);
    return { x: x(d.getTime()), text: clock(d.toISOString()) };
  });
  const hiP = pts[temps.indexOf(Math.max(...temps))], loP = pts[temps.indexOf(Math.min(...temps))];
  return {
    w, h, base, bars, labels,
    line: line(ahead),
    // The recorded line runs on into the forecast's first hour, so the two join up.
    pastLine: past.length ? line(ahead.length ? [...past, ahead[0]] : past) : "",
    hi: { x: x(hiP.ms), y: yT(hiP.temp) - 4, text: `${Math.round(hiP.temp)}°` },
    lo: { x: x(loP.ms), y: yT(loP.temp) + 12, text: `${Math.round(loP.temp)}°` },
    rain: ahead.reduce((a, p) => a + (p.rain_mm || 0), 0),
    xAt: (ms) => (ms < day0 || ms > day0 + span ? null : x(ms)),
    left,
  };
};

// BR-UI-14: "Now 30° outside, 27° inside" (today only).
const nowLine = (now) => {
  const parts = [];
  if (now?.outside != null) parts.push(`${Math.round(now.outside)}° outside`);
  if (now?.inside != null) parts.push(`${Math.round(now.inside)}° inside`);
  return parts.length ? `Now ${parts.join(", ")}` : "";
};

// BR-UI-15: the events of the days after the one shown, each once, on its first day.
const laterThisWeek = (days, sel) => {
  const out = [];
  for (const d of days.slice(sel + 1)) {
    for (const ev of d.events || []) if (!ev.continues) out.push({ date: d.date, ev });
  }
  return out;
};

// BR-UI-16: "was due Mon 28 Dec", "due today", "due tomorrow", "due Fri 2 Jan (in 3 days)".
const dueText = (r) => {
  const d = localDate(r.next_due).toLocaleDateString("en-AU", { weekday: "short", day: "numeric", month: "short" }).replace(",", "");
  if (r.days < 0) return `was due ${d}`;
  if (r.days === 0) return "due today";
  if (r.days === 1) return "due tomorrow";
  return `due ${d} (in ${r.days} days)`;
};

// BR-UI-17: energy now, as the screen shows it (BR-SCR-15).
const energyParts = (e) => {
  if (!e) return [];
  const kw = (v) => `${v.toFixed(1)} kW`;
  const parts = [];
  if (e.use_kw != null) parts.push({ key: "use", text: `Using ${kw(e.use_kw)}` });
  if (e.solar_kw != null) parts.push({ key: "solar", text: `Solar ${kw(Math.max(e.solar_kw, 0))}` });
  if (e.battery_pct != null) parts.push({ key: "battery", text: `Battery ${Math.round(e.battery_pct)}%` });
  if (e.car_charging) parts.push({ key: "car", text: `Car charging${e.car_kw ? ` ${kw(e.car_kw)}` : ""}` });
  else if (e.car_plugged) parts.push({ key: "car", text: "Car plugged in, not charging" });
  else if (e.car_plugged === false || e.car_charging === false) parts.push({ key: "car", text: "Car not plugged in" });
  return parts;
};

// BR-UI-18: the air con, as the screen shows it (BR-SCR-16).
const airConLines = (ac) => {
  let status = "";
  if (ac.mode && ac.mode.toLowerCase() !== "off") {
    status = ac.running ? `${ac.mode} · running` : ac.calling ? `${ac.mode} · idle` : `${ac.mode} · idle, no zone calling`;
  } else if (ac.mode) status = "Off";
  else if (ac.running != null) status = ac.running ? "Running" : "Idle";
  const zs = ac.zones || [];
  const zones = zs.map((z) => ({
    zone: z,
    temps: [z.temperature != null ? `${z.temperature.toFixed(1)}°` : "", z.target != null ? `set ${+z.target}°` : ""].filter(Boolean).join(" · "),
  }));
  const which = (test) => {
    const names = zs.filter(test).map((z) => z.name);
    return names.length === zs.length && zs.length > 1 ? "all zones" : names.join(", ");
  };
  const flags = [];
  if (zs.some((z) => z.thermostat === false)) flags.push(`Thermostat off: ${which((z) => z.thermostat === false)}`);
  if (zs.some((z) => z.offline)) flags.push(`Sensor offline: ${which((z) => z.offline)}`);
  if (ac.pause) flags.push("Price spike pause");
  if (ac.smart_off) flags.push("Smart control off");
  if (ac.guard) flags.push("Supply guard on");
  return { status, zones, flags };
};

const LOGIC = {
  duration, localDate, weatherEmoji, dayLabel, stripMarks, eventTime, personLine, foldRoutines, filterGroups, headsUp,
  tileEdge, tileStatus, jobActions, actionCall, jobKey, pruneGone, timeline, hourlyGraph, jobsApi, esc,
  nowLine, laterThisWeek, dueText, energyParts, airConLines,
};

// ------------------------------------------------------------ the card

const STYLE = `
  :host { display: block; }
  ha-card { padding: 12px 12px 16px; }
  .top { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 8px; }
  .title { font-size: 1.2em; font-weight: 500; }
  select { font: inherit; padding: 4px 6px; border-radius: 6px; border: 1px solid var(--divider-color); background: var(--card-background-color); color: var(--primary-text-color); }
  .week { display: grid; grid-template-columns: repeat(7, 1fr); gap: 4px; margin-bottom: 12px; }
  .day { border: 1px solid var(--divider-color); border-radius: 8px; padding: 6px 2px; text-align: center; cursor: pointer; background: none; color: inherit; font: inherit; }
  .day.sel { border-color: var(--primary-color); background: color-mix(in srgb, var(--primary-color) 12%, transparent); }
  .day .wd { font-size: .75em; color: var(--secondary-text-color); }
  .day .num { font-size: 1.1em; font-weight: 500; }
  .day .wx, .day .marks { font-size: .7em; color: var(--secondary-text-color); min-height: 1.2em; }
  .dot { display: inline-block; width: 6px; height: 6px; border-radius: 50%; background: var(--error-color); vertical-align: middle; }
  .head { font-size: 1.1em; font-weight: 500; }
  .wxline { color: var(--secondary-text-color); margin-bottom: 8px; }
  h3 { font-size: .85em; text-transform: uppercase; letter-spacing: .05em; color: var(--secondary-text-color); margin: 14px 0 6px; font-weight: 500; }
  .row { padding: 6px 0; border-bottom: 1px solid var(--divider-color); }
  .row:last-child { border-bottom: none; }
  .row .sub { font-size: .85em; color: var(--secondary-text-color); }
  .job { cursor: pointer; }
  .over { color: var(--error-color); }
  .person { font-weight: 500; margin-top: 8px; }
  .room { font-size: .8em; color: var(--secondary-text-color); margin: 6px 0 0; }
  .session { border-left: 3px solid var(--primary-color); padding-left: 8px; margin-bottom: 8px; }
  .chip { display: inline-block; padding: 2px 8px; border-radius: 10px; background: var(--secondary-background-color); margin: 0 4px 4px 0; font-size: .9em; }
  .now { border-top: 2px solid var(--primary-color); margin: 2px 0; font-size: .7em; color: var(--primary-color); }
  .heads { background: color-mix(in srgb, var(--error-color) 10%, transparent); border-radius: 8px; padding: 6px 10px; }
  .empty { color: var(--secondary-text-color); padding: 6px 0; }
  .row.past { opacity: .55; }
  .live { color: var(--primary-color); font-weight: 500; }
  .wxgraph { width: 100%; max-width: 560px; height: auto; display: block; margin: 0 0 6px; }
  .wxgraph .tline { fill: none; stroke: var(--warning-color, #f59e0b); stroke-width: 2; stroke-linejoin: round; }
  .wxgraph .tpast { fill: none; stroke: var(--secondary-text-color); stroke-width: 2; stroke-linejoin: round; opacity: .6; }
  .wxgraph .pastbg { fill: var(--secondary-text-color); opacity: .08; }
  .wxgraph .rain { fill: var(--info-color, #039be5); opacity: .7; }
  .wxgraph text { font-size: 10px; fill: var(--secondary-text-color); }
  .wxgraph .tlab { fill: var(--primary-text-color); font-weight: 500; }
  .wxgraph .nowx { stroke: var(--primary-color); stroke-width: 1.5; stroke-dasharray: 3 2; }
  .wxgraph .base { stroke: var(--divider-color); stroke-width: 1; }
  /* Job tiles: the same look as the Household Management card's tiles (its BR-UI-11). */
  button { font: inherit; color: inherit; cursor: pointer; border: none; background: none; }
  .strip { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 230px), 1fr)); gap: 8px; margin: 4px 0 12px; }
  .rt { display: flex; align-items: center; gap: 6px; padding: 8px 8px 8px 12px; border-radius: 12px; background: var(--secondary-background-color);
    border-left: 4px solid var(--divider-color); min-width: 0; }
  .rt.due, .rt.in_progress { border-left-color: var(--warning-color, #f59e0b); }
  .rt.soon { border-left-color: color-mix(in srgb, var(--warning-color, #f59e0b) 45%, transparent); }
  .rt.needed { border-left-color: var(--primary-color); }
  .rt.overdue { border-left-color: var(--error-color, #db4437); }
  .rt .main { flex: 1; min-width: 0; cursor: pointer; }
  .rt .name { font-weight: 500; overflow: hidden; display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; line-height: 1.25; overflow-wrap: anywhere; }
  .rt .sub { font-size: .85em; color: var(--secondary-text-color); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .rt .sub.late { color: var(--error-color, #db4437); font-weight: 500; }
  .rt .act-w { display: block; font-size: .7em; font-weight: 700; letter-spacing: .06em; text-transform: uppercase; color: var(--primary-color); line-height: 1.3; }
  .tick { width: 36px; height: 36px; border-radius: 50%; border: 2px solid var(--divider-color); display: grid; place-items: center; font-size: 1.2em; flex: none; }
  .tick:hover { border-color: var(--success-color, #43a047); color: var(--success-color, #43a047); }
  .tick.snooze { width: 30px; height: 30px; font-size: .9em; --mdc-icon-size: 18px; color: var(--secondary-text-color); }
  .tick.snooze:hover { border-color: var(--primary-color); color: var(--primary-color); }
  household-job-tile { display: block; min-width: 0; }
  household-job-tile[missing] { display: none; }
  .strip.routines .rt { background: transparent; border-top: 1px solid var(--divider-color); border-right: 1px solid var(--divider-color); border-bottom: 1px solid var(--divider-color); padding-top: 6px; padding-bottom: 6px; }
  .sublane { display: flex; align-items: center; gap: 4px; margin: 8px 0 4px; font-size: .8em; font-weight: 700; letter-spacing: .04em; color: var(--secondary-text-color); --mdc-icon-size: 16px; }
  .panels { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 8px 16px; }
  .later .when { display: inline-block; min-width: 6.5em; font-size: .85em; color: var(--secondary-text-color); }
  .rem { display: flex; justify-content: space-between; gap: 8px; }
  .rem .due { font-size: .85em; color: var(--secondary-text-color); white-space: nowrap; }
  .rem.late .due { color: var(--error-color, #db4437); font-weight: 500; }
  .energy { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 6px 12px; }
  .energy div { display: flex; align-items: center; gap: 6px; --mdc-icon-size: 18px; }
  .energy ha-icon { color: var(--secondary-text-color); }
  .zone { display: flex; align-items: center; gap: 8px; padding: 3px 0; }
  .zone .z { flex: 1; }
  .zone .t { font-size: .9em; color: var(--secondary-text-color); white-space: nowrap; }
  .zone .door { width: 10px; height: 10px; border-radius: 50%; border: 2px solid var(--secondary-text-color); flex: none; }
  .zone .door.open { background: var(--primary-color); border-color: var(--primary-color); }
  .acstatus { font-weight: 500; margin-bottom: 2px; }
  .flag { font-size: .85em; color: var(--warning-color, #f59e0b); }
  #toast { position: sticky; bottom: 0; margin-top: 8px; padding: 8px 12px; border-radius: 8px; background: var(--primary-text-color); color: var(--card-background-color); font-size: .9em; }
  #toast[hidden] { display: none; }
`;

class ClayrCard extends HTMLElement {
  static get logic() { return LOGIC; }

  setConfig(config) {
    this._config = { ...(config || {}) };
    this._sel = this._sel || 0;
    this._filter = this._loadFilter();
    if (!this.shadowRoot) {
      this.attachShadow({ mode: "open" });
      this.shadowRoot.innerHTML = `<style>${STYLE}</style><ha-card><div id="body"><div class="empty">Loading the day planner…</div></div><div id="toast" hidden></div></ha-card>`;
      this.shadowRoot.addEventListener("click", (e) => this._click(e));
      this.shadowRoot.addEventListener("change", (e) => this._change(e));
      // BR-UI-12: the Jobs card's tile says when it starts and ends an action on a job.
      this.shadowRoot.addEventListener("household-job-action", (e) => this._jobAction(e.detail || {}));
      // BR-UI-12: dashboards load the cards' scripts in any order, so if the Jobs card's script
      // comes after this one, draw again with its tiles once it's there.
      if (!jobsApi() && customElements.whenDefined) {
        customElements.whenDefined(JOBS_TILE).then(() => this._render()).catch(() => {});
      }
    }
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    this.shadowRoot?.querySelectorAll(JOBS_TILE).forEach((t) => { t.hass = hass; });
    if (first || (!this._unsub && !this._subscribing)) this._subscribe();
  }

  connectedCallback() { if (this._hass && !this._unsub) this._subscribe(); }

  disconnectedCallback() {
    if (this._unsub) { this._unsub.then((u) => u && u()).catch(() => {}); this._unsub = null; }
  }

  getCardSize() { return 8; }

  static getStubConfig() { return {}; }

  _loadFilter() {
    try { return localStorage.getItem(FILTER_KEY) || this._config.person || "all"; } catch (e) { return this._config.person || "all"; }
  }

  _subscribe() {
    if (!this._hass?.connection || this._subscribing) return;
    this._subscribing = true;
    this._unsub = this._hass.connection.subscribeMessage((msg) => {
      if (msg.ready === false) return; // mid-reload: keep what's shown
      this._data = msg;
      this._gone = pruneGone(this._gone || new Map(), msg.days, Date.now()); // BR-UI-10
      this._render();
    }, { type: `${DOMAIN}/subscribe` }).catch((err) => {
      this._unsub = null;
      this._error = err?.message || "Clayr isn't set up";
      this._render();
      return null;
    }).finally(() => { this._subscribing = false; });
  }

  _click(e) {
    const actBtn = e.target.closest("[data-act]");
    if (actBtn) { this._act(actBtn.dataset.act, actBtn.dataset.job, actBtn.dataset.name); return; }
    const dayBtn = e.target.closest("[data-day]");
    if (dayBtn) { this._sel = Number(dayBtn.dataset.day); this._render(); return; }
    const job = e.target.closest("[data-entity]");
    if (job) this._openJob(job.dataset.jobId, job.dataset.entity);
  }

  // BR-UI-13: a job's details are the Jobs card's own sheet where its API offers it,
  // otherwise the job's entity details.
  async _openJob(jobId, entityId) {
    const api = jobsApi();
    if (api && jobId) {
      try { if (await api.openJob(this._hass, jobId)) return; } catch (err) { /* fall back below */ }
    }
    this.dispatchEvent(new CustomEvent("hass-more-info", { detail: { entityId }, bubbles: true, composed: true }));
  }

  // BR-UI-12/10: hide a job as its tile starts an action; bring it back if the action fails.
  _jobAction({ job_id: id, phase }) {
    if (!id) return;
    this._gone = this._gone || new Map();
    if (phase === "start") {
      const job = findJob(this._data?.days, id) || { id };
      this._gone.set(id, { key: jobKey(job), at: Date.now() });
    } else if (phase === "error") this._gone.delete(id);
    else return;
    this._render();
  }

  async _act(act, id, name) {
    if (!this._hass || this._gone?.has(id)) return;
    const job = findJob(this._data?.days, id) || { id };
    // BR-UI-10: hide the tile now; it comes back only if the new days show it unchanged.
    this._gone = this._gone || new Map();
    this._gone.set(id, { key: jobKey(job), at: Date.now() });
    this._render();
    const call = actionCall(act, job);
    try {
      await this._hass.callService(call.domain, call.service, call.data);
      this._toast(act === "snooze" ? `Snoozed to tomorrow: ${name}` : job.stage_count && job.stage_number < job.stage_count ? `Ticked ${job.stage_name}: ${name}` : `Done: ${name}`);
    } catch (err) {
      this._gone.delete(id);
      this._render();
      this._toast(`Couldn't ${act === "snooze" ? "snooze" : "tick off"} ${name}: ${err?.message || err}`);
    }
  }

  _toast(text) {
    const t = this.shadowRoot?.getElementById("toast");
    if (!t) return;
    t.textContent = text;
    t.hidden = false;
    clearTimeout(this._toastTimer);
    this._toastTimer = setTimeout(() => { t.hidden = true; }, 4000);
  }

  _change(e) {
    if (e.target.id === "filter") {
      this._filter = e.target.value;
      try { localStorage.setItem(FILTER_KEY, this._filter); } catch (err) { /* private mode */ }
      this._render();
    }
  }

  _listName(entityId) {
    return this._hass?.states?.[entityId]?.attributes?.friendly_name || entityId;
  }

  _render() {
    const body = this.shadowRoot?.getElementById("body");
    if (!body) return;
    if (this._error && !this._data) { body.innerHTML = `<div class="empty">${esc(this._error)}</div>`; return; }
    if (!this._data?.days) return;
    const days = this._data.days;
    if (this._sel >= days.length) this._sel = 0;
    const day = days[this._sel];
    const people = this._data.people || [];
    const filter = this._filter;
    const parts = [];

    // Top: title and the person filter (BR-UI-05).
    const options = [`<option value="all"${filter === "all" ? " selected" : ""}>Everyone</option>`]
      .concat(people.map((p) => `<option value="${esc(p.person)}"${filter === p.person ? " selected" : ""}>${esc(p.name)}</option>`));
    parts.push(`<div class="top"><div class="title">${esc(this._config.title || "Day planner")}</div>${people.length ? `<select id="filter">${options.join("")}</select>` : ""}</div>`);

    // Week strip (BR-UI-02).
    parts.push(`<div class="week">${days.map((d, i) => {
      const l = dayLabel(d), m = stripMarks(d);
      const marks = [m.events ? `📅${m.events}` : "", m.jobs ? `✓${m.jobs}` : ""].filter(Boolean).join(" ");
      return `<button class="day${i === this._sel ? " sel" : ""}" data-day="${i}" aria-label="${esc(l.long)}">
        <div class="wd">${esc(d.today ? "Today" : l.weekday)}</div><div class="num">${l.number}</div>
        <div class="wx">${esc(m.weather)}</div>
        <div class="marks">${esc(marks)} ${m.overdue ? '<span class="dot" title="Overdue"></span>' : ""}</div>
      </button>`;
    }).join("")}</div>`);

    // Header and weather.
    const label = dayLabel(day);
    parts.push(`<div class="head">${esc(label.long)}</div>`);
    const extra = this._data.now || {};
    const nl = day.today ? nowLine(extra) : "";
    if (nl) parts.push(`<div class="wxline nowline">${esc(nl)}</div>`);
    if (day.weather) {
      const w = day.weather;
      const bits = [`${weatherEmoji(w.condition)} ${w.condition || ""}`.trim()];
      if (w.high != null) bits.push(`${Math.round(w.high)}°${w.low != null ? ` / ${Math.round(w.low)}°` : ""}`);
      if (w.rain_chance != null) bits.push(`${Math.round(w.rain_chance)}% rain`);
      else if (w.rain_mm) bits.push(`${w.rain_mm} mm rain`);
      parts.push(`<div class="wxline">${esc(bits.join(", "))}</div>`);
    }
    parts.push(this._graph(day));

    // Heads up (BR-UI-04).
    const hu = headsUp(day);
    if (hu.items.length) {
      parts.push(`<h3>Heads up</h3><div class="heads">${hu.items.map((x) => `<div class="row${x.job ? " job" : ""}"${x.job ? ` data-entity="${esc(x.job.entity_id)}" data-job-id="${esc(x.job.id)}"` : ""}>${esc(x.text)}</div>`).join("")}${hu.more ? `<div class="row sub">and ${hu.more} more</div>` : ""}</div>`);
    }

    // Timeline (BR-UI-03).
    parts.push(`<h3>Events</h3>`);
    const allDay = day.events.filter((e) => e.all_day || (e.continues && e.last !== day.date));
    if (!day.events.length) parts.push(`<div class="empty">No events</div>`);
    if (allDay.length) parts.push(`<div>${allDay.map((e) => `<span class="chip" title="${esc(eventTime(e, day.date))}">${esc(e.title)}</span>`).join("")}</div>`);
    for (const item of timeline(day)) {
      if (item.kind === "now") { parts.push(`<div class="now">now · ${esc(clock(new Date().toISOString()))}</div>`); continue; }
      const e = item.ev;
      const when = `${eventTime(e, day.date)}${e.location ? ` · ${e.location}` : ""}`;
      parts.push(`<div class="row${item.past ? " past" : ""}"><div>${esc(e.title)}${item.live ? ' <span class="live">· on now</span>' : ""}</div><div class="sub">${esc(when)}</div></div>`);
    }

    // Later this week (BR-UI-15).
    const later = laterThisWeek(days, this._sel);
    if (later.length) {
      parts.push(`<h3>Later this week</h3>${later.map(({ date, ev }) => {
        const d = localDate(date).toLocaleDateString("en-AU", { weekday: "short", day: "numeric" }).replace(",", "");
        const t = ev.all_day || !ev.start ? "" : ` ${clock(ev.start)}`;
        return `<div class="row later"><span class="when">${esc(d + t)}</span>${esc(ev.title)}</div>`;
      }).join("")}`);
    }

    // Jobs (BR-UI-06/07).
    const jobs = day.jobs;
    const groups = filterGroups(jobs.groups, filter);
    parts.push(`<h3>Jobs</h3>`);
    for (const s of jobs.sessions || []) {
      const ticks = s.total != null ? `${s.done ?? 0} of ${s.total} done` : "";
      parts.push(`<div class="session"><div class="person">${esc(s.name)}</div><div class="sub">${esc(ticks)}</div>${this._tiles(s.jobs)}</div>`);
    }
    if (!groups.length && !(jobs.sessions || []).length) parts.push(`<div class="empty">No jobs${filter !== "all" && jobs.groups.length ? " for this person" : ""}</div>`);
    for (const g of groups) {
      const folded = foldRoutines(g);
      parts.push(`<div class="person">${esc(personLine(g))}</div>`);
      const routine = this._visible(folded.routine);
      if (routine.length) {
        parts.push(`<div class="sublane"><ha-icon icon="mdi:sync"></ha-icon>Routines</div>${this._tiles(routine, true)}`);
      }
      for (const r of folded.rooms) {
        const shown = this._visible(r.jobs);
        if (shown.length) parts.push(`<div class="room">${esc(r.room || "No room")}</div>${this._tiles(shown)}`);
      }
    }

    // To-dos due (BR-UI-08).
    if (day.todos.length) {
      parts.push(`<h3>To-dos due</h3>${day.todos.map((t) => `<div class="row"><div${t.overdue ? ' class="over"' : ""}>${esc(t.title)}</div><div class="sub">${esc(this._listName(t.list))}${t.due_time ? ` · ${esc(clock(t.due_time))}` : ""}${t.overdue ? " · overdue" : ""}</div></div>`).join("")}`);
    }

    // Reminders, energy and the air con, side by side where there's room (BR-UI-16/17/18).
    const panels = [];
    const reminders = this._data.reminders;
    if (Array.isArray(reminders)) {
      panels.push(`<div><h3>Reminders</h3>${reminders.length ? reminders.map((r) => `<div class="row rem${r.overdue ? " late" : ""}"><span>${esc(r.name)}</span><span class="due">${esc(dueText(r))}</span></div>`).join("") : '<div class="empty">No reminders coming up</div>'}</div>`);
    }
    const energy = day.today ? energyParts(extra.energy) : [];
    if (energy.length) {
      const icons = { use: "mdi:home-lightning-bolt", solar: "mdi:solar-power", battery: "mdi:home-battery", car: "mdi:ev-station" };
      panels.push(`<div><h3>Energy</h3><div class="energy">${energy.map((p) => `<div><ha-icon icon="${icons[p.key]}"></ha-icon>${esc(p.text)}</div>`).join("")}</div></div>`);
    }
    if (day.today && extra.air_con) {
      const a = airConLines(extra.air_con);
      panels.push(`<div><h3>Air con</h3>${a.status ? `<div class="acstatus">${esc(a.status)}</div>` : ""}${a.zones.map(({ zone, temps }) => `<div class="zone"><span class="door${zone.open ? " open" : ""}" title="${zone.open ? "Open" : "Closed"}"></span><span class="z">${esc(zone.name)}</span><span class="t">${esc(temps)}</span></div>`).join("")}${a.flags.map((f) => `<div class="flag">${esc(f)}</div>`).join("")}</div>`);
    }
    if (panels.length) parts.push(`<div class="panels">${panels.join("")}</div>`);

    body.innerHTML = parts.join("");
    body.querySelectorAll(JOBS_TILE).forEach((t) => { t.hass = this._hass; });
  }

  // BR-UI-10: a tile tapped a moment ago stays hidden until the new days show it changed.
  _visible(jobs) {
    return jobs.filter((j) => j.about || !this._gone?.has(j.id));
  }

  _tiles(jobs, routine = false) {
    const shown = this._visible(jobs);
    const api = jobsApi();
    return shown.length ? `<div class="strip${routine ? " routines" : ""}">${shown.map((j) => api && !j.about ? this._jobsTile(j, routine) : this._tile(j)).join("")}</div>` : "";
  }

  // BR-UI-12: the Jobs card's own tile, by its API: the job's id, the routine look, and
  // Snooze (1 day) beside the tick. A worked-out repeat keeps Clayr's tile (BR-UI-06).
  _jobsTile(j, routine) {
    return `<household-job-tile job-id="${esc(j.id)}" data-job="${esc(j.id)}"${routine ? ' variant="routine"' : ""} actions="snooze" snooze-days="${SNOOZE_DAYS}"></household-job-tile>`;
  }

  // BR-UI-06: a job as the Jobs card draws it: coloured left edge, name (the action small
  // above the object), one status line, and the tick; Snooze beside it (BR-UI-09).
  _tile(j) {
    const name = j.object ? `<span class="act-w">${esc(j.action || "")}</span>${esc(j.object)}` : esc(j.name);
    const acts = jobActions(j);
    const tickLabel = j.stage_count ? `Tick off ${j.stage_name} for ${j.name}` : `Mark ${j.name} done`;
    const buttons = [
      acts.includes("snooze") ? `<button class="tick snooze" data-act="snooze" data-job="${esc(j.id)}" data-name="${esc(j.name)}" title="Snooze to tomorrow" aria-label="Snooze ${esc(j.name)} to tomorrow"><ha-icon icon="mdi:alarm-snooze"></ha-icon></button>` : "",
      acts.includes("done") ? `<button class="tick" data-act="done" data-job="${esc(j.id)}" data-name="${esc(j.name)}" title="${j.stage_count ? esc(j.stage_name) : "Done"}" aria-label="${esc(tickLabel)}">✓</button>` : "",
    ].join("");
    return `<div class="rt ${esc(tileEdge(j))}"><div class="main" data-entity="${esc(j.entity_id)}" data-job-id="${esc(j.id)}" role="button" tabindex="0">
      <div class="name">${name}</div><div class="sub${j.overdue ? " late" : ""}">${esc(tileStatus(j))}</div></div>${buttons}</div>`;
  }

  // BR-UI-11: the day's hourly forecast as a small graph, when the weather entity has one.
  _graph(day) {
    const g = hourlyGraph(day.hourly, day.date);
    if (!g) return "";
    const bars = g.bars.filter((b) => b.h).map((b) => `<rect class="rain" x="${b.x.toFixed(1)}" y="${b.y.toFixed(1)}" width="${b.w.toFixed(1)}" height="${b.h.toFixed(1)}" rx="1"><title>${esc(`${b.mm} mm`)}</title></rect>`).join("");
    const labels = g.labels.map((l) => `<text x="${l.x.toFixed(1)}" y="${g.h - 4}" text-anchor="middle">${esc(l.text)}</text>`).join("");
    const nx = day.today ? g.xAt(Date.now()) : null;
    const nowLine = nx === null ? "" : `<rect class="pastbg" x="${g.left}" y="0" width="${(nx - g.left).toFixed(1)}" height="${g.base}"></rect><line class="nowx" x1="${nx.toFixed(1)}" x2="${nx.toFixed(1)}" y1="8" y2="${g.base}"></line>`;
    const rain = g.rain ? `, ${Math.round(g.rain * 10) / 10} mm rain` : "";
    return `<svg class="wxgraph" viewBox="0 0 ${g.w} ${g.h}" role="img" aria-label="${esc(`Hourly forecast: ${g.lo.text} to ${g.hi.text}${rain}`)}">
      <line class="base" x1="0" x2="${g.w}" y1="${g.base}" y2="${g.base}"></line>${bars}
      ${nowLine}${g.pastLine ? `<polyline class="tpast" points="${g.pastLine}"></polyline>` : ""}${g.line ? `<polyline class="tline" points="${g.line}"></polyline>` : ""}
      <text class="tlab" x="${g.hi.x.toFixed(1)}" y="${g.hi.y.toFixed(1)}" text-anchor="middle">${esc(g.hi.text)}</text>
      <text class="tlab" x="${g.lo.x.toFixed(1)}" y="${g.lo.y.toFixed(1)}" text-anchor="middle">${esc(g.lo.text)}</text>${labels}</svg>`;
  }
}

if (!customElements.get("clayr-card")) {
  customElements.define("clayr-card", ClayrCard);
  window.customCards = window.customCards || [];
  window.customCards.push({ type: "clayr-card", name: "Clayr day planner", description: "Today and the next 6 days: events, jobs, to-dos and weather." });
  console.info(`%c CLAYR-CARD %c ${VERSION} `, "background:#3b5;color:#fff", "");
}
