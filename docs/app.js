"use strict";
const byId = id => document.getElementById(id);
const select = byId("day");
const status = byId("status");
const observation = byId("observation");
const datePattern = /^\d{4}-\d{2}-\d{2}$/;
let request = 0;
async function loadJSON(path) {
  const response = await fetch(path, {cache: "no-cache"});
  if (!response.ok) throw new Error("Observation data unavailable");
  return response.json();
}
function metric(label, value) {
  const div = document.createElement("div");
  div.className = "metric";
  const name = document.createElement("span");
  name.textContent = label;
  const number = document.createElement("strong");
  number.textContent = value;
  div.append(name, number);
  return div;
}
async function loadDay(day) {
  if (!datePattern.test(day)) return;
  const token = ++request;
  observation.hidden = true;
  status.hidden = false;
  status.textContent = "Loading observation…";
  try {
    const base = "observations/" + day + "/";
    const s = await loadJSON(base + "summary.json");
    if (token !== request) return;
    const duration = (s.observed_seconds / 3600).toFixed(2);
    byId("metrics").replaceChildren(
      metric("Observed hours", duration),
      metric("Records", s.records.toLocaleString("en-GB")),
      metric("Eligible records", s.eligible_records.toLocaleString("en-GB")),
      metric("Internal gaps", s.gaps),
      metric("Receiver gain", s.gain_db.join(" / ") + " dB"),
      metric("Candidate records", s.candidate_records)
    );
    byId("daily-link").href = base + "daily.png";
    byId("daily-image").src = base + "daily.png";
    byId("events-note").textContent =
      "Unclassified candidates. " + s.events.length + " of " + s.candidate_groups_post_warmup +
      " post-warm-up groups plotted (up to three strongest). Maxima across frequencies may not coincide.";
    const events = byId("events");
    events.replaceChildren();
    for (const e of s.events) {
      if (!/^event-\d{6}\.png$/.test(e.image)) continue;
      const figure = document.createElement("figure");
      const link = document.createElement("a");
      link.href = base + e.image;
      const image = document.createElement("img");
      image.src = link.href;
      image.loading = "lazy";
      image.alt = "Candidate max-hold spectrum at " + e.start_utc;
      const caption = document.createElement("figcaption");
      caption.textContent = e.start_utc.slice(11,19) + " UTC · +" +
        e.peak_excess_db.toFixed(1) + " dB excess · " + e.bins_gt6db + " bins";
      link.append(image);
      figure.append(link, caption);
      events.append(figure);
    }
    status.textContent = (s.source_utc_day_complete ? "Near-full day coverage" : "Incomplete day coverage") +
      " · " + s.start_utc.replace("T"," ").slice(0,19) + " — " + s.end_utc.replace("T"," ").slice(0,19) + " UTC";
    observation.hidden = false;
    history.replaceState(null, "", "#" + day);
  } catch {
    if (token === request) status.textContent = "Could not load this observation. Try again later.";
  }
}
async function init() {
  try {
    const days = (await loadJSON("index.json")).filter(d => datePattern.test(d.date));
    select.replaceChildren();
    for (const d of days) {
      const o = document.createElement("option");
      o.value = d.date;
      o.textContent = d.date + (d.source_utc_day_complete ? "" : " · incomplete");
      select.append(o);
    }
    if (!days.length) {
      status.textContent = "No daily observations published yet.";
      return;
    }
    const requested = location.hash.slice(1);
    select.value = days.some(d => d.date === requested) ? requested : days[0].date;
    select.disabled = false;
    select.addEventListener("change", () => loadDay(select.value));
    await loadDay(select.value);
  } catch { status.textContent = "Observation index unavailable."; }
}
init();
