/* global d3 */

// This file is quite long (~800 loc) because it is the whole first viz, not
// just a D3 line() call. Pick a race, hover a day, click Senate days for
// headlines, overlay Silver Bulletin when we can match the race.
//
// Roughly what the lines are doing:
//   dates / helpers     — calendar day in Eastern Time, dropdown, legend fade
//   headlines panel     — open/close and fill the list when you click a day
//   renderChart         — most of the file: scales, axes, Polymarket + Silver
//                         lines, hover band, tooltip HTML
//   main()              — load json/csv, then first paint
//
// The other two charts live in difference.js and accuracy.js.

const ODDS_URLS = [
  "../data/senate_odds_history.json",
  "../data/house_odds_history.json",
];
const HEADLINE_URLS = [
  "../data/headlines.json",
];

const PARTY_COLOR = {
  D: "var(--dem)",
  R: "var(--rep)",
  I: "var(--ind)",
};

const parseTime = d3.isoParse;
const ET = "America/New_York";

// ---- dates ----
// Odds timestamps include an offset (e.g. 2026-09-01T02:00:00-04:00).
// We treat the YYYY-MM-DD prefix as the calendar day. Hover still asks
// Intl for New York's date so the mouse maps to that same day.

function dayKey(date) {
  if (typeof date === "string") return date.slice(0, 10);
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: ET,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(date);
}

function nextDay(key) {
  const d = new Date(`${key}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + 1);
  return d.toISOString().slice(0, 10);
}

// Midnight in New York. 2026 DST ended Nov 1, so we switch offset then.
function dayStart(key) {
  const off = key >= "2026-11-01" ? "-05:00" : "-04:00";
  return new Date(`${key}T00:00:00${off}`);
}

function dayRange(dateOrKey) {
  const key = dayKey(dateOrKey);
  const start = dayStart(key);
  const end = dayStart(nextDay(key));
  return {
    key,
    start,
    end,
    mid: new Date((start.getTime() + end.getTime()) / 2),
  };
}

function dayTicks(start, end, every) {
  const values = [];
  let key = dayKey(start);
  const last = dayKey(end);
  while (key <= last) {
    values.push(dayStart(key));
    key = nextDay(key);
  }
  const ticks = values.filter((_, i) => i % every === 0);
  if (ticks.at(-1)?.getTime() !== values.at(-1)?.getTime()) {
    ticks.push(values.at(-1));
  }
  return ticks;
}

function formatDayLong(date) {
  return new Intl.DateTimeFormat("en-US", {
    timeZone: ET,
    weekday: "long",
    month: "long",
    day: "numeric",
    year: "numeric",
  }).format(date);
}

function formatDayShort(date) {
  return new Intl.DateTimeFormat("en-US", {
    timeZone: ET,
    month: "short",
    day: "numeric",
  }).format(date);
}

const els = {
  raceSelect: document.querySelector("#race-select"),
  workspace: document.querySelector("#workspace"),
  chart: document.querySelector("#chart"),
  chartTitle: document.querySelector("#chart-title"),
  legend: document.querySelector("#legend"),
  status: document.querySelector("#status"),
  tooltip: document.querySelector("#tooltip"),
  headlinesPanel: document.querySelector("#headlines-panel"),
  headlinesTitle: document.querySelector("#headlines-title"),
  headlinesQuery: document.querySelector("#headlines-query"),
  headlinesList: document.querySelector("#headlines-list"),
  headlinesEmpty: document.querySelector("#headlines-empty"),
  headlinesClose: document.querySelector("#headlines-close"),
};

const state = {
  points: [],
  races: [],
  silver: [],
  selected: null,
  selectedDay: null, // Date at local noon proxy; compared via day key
  headlines: null, // full payload races map
  visible: {}, // legend checkboxes; false = faded, not removed
};

// Fade instead of hiding so the axes stay the same while you isolate a line.
const FADED_OPACITY = 0.18;

// True unless the legend checkbox for this series is off.
function seriesVisible(key) {
  return state.visible[key] !== false;
}

// Turn a series on/off from the legend, then fade the matching paths.
function setSeriesVisible(key, on) {
  state.visible[key] = on;
  applySeriesVisibility();
}

// Set opacity on chart paths + legend items from state.visible.
function applySeriesVisibility() {
  d3.select(els.chart)
    .selectAll("[data-series-key]")
    .style("opacity", function () {
      return seriesVisible(this.getAttribute("data-series-key"))
        ? 1
        : FADED_OPACITY;
    });
  d3.select(els.legend)
    .selectAll(".legend-item")
    .classed("is-faded", function () {
      return !seriesVisible(this.getAttribute("data-series-key"));
    });
}

// CSS color for D / R / I.
function partyColor(party) {
  return PARTY_COLOR[party] || "var(--other)";
}

// Max market volume in a race (used to sort the dropdown).
function raceVolume(points) {
  return d3.max(points, (d) => d.market_volume || 0) || 0;
}

// Unique Senate/House races from the odds points, Senate first.
function buildRaceIndex(points) {
  const byState = d3.group(points, (d) => d.state);
  const races = [];

  for (const [name, rows] of byState) {
    if (!name) continue;
    const chamber = rows[0]?.race === "house" ? "house" : "senate";
    races.push({
      key: name,
      chamber,
      label: chamber === "house" ? `${name} House` : `${name} Senate`,
      volume: raceVolume(rows),
    });
  }

  races.sort((a, b) => {
    if (a.chamber !== b.chamber) return a.chamber === "senate" ? -1 : 1;
    return b.volume - a.volume || a.label.localeCompare(b.label);
  });
  return races;
}

// 0–1 probability as "48.1%".
function formatOdds(v) {
  return `${(v * 100).toFixed(1)}%`;
}

// One odds point per candidate for a given day (nearest timestamp that day).
function oddsForDay(series, day) {
  const { key, mid } = dayRange(day);
  const anchor = mid.getTime();

  return series
    .map((s) => {
      const onDay = s.values.filter((pt) => dayKey(pt.date) === key);
      let pt = null;
      if (onDay.length) {
        pt = onDay.reduce((best, cur) =>
          Math.abs(cur.date - anchor) < Math.abs(best.date - anchor) ? cur : best,
        );
      } else if (s.values.length) {
        // fall back to nearest overall point if that day has a gap
        pt = s.values.reduce((best, cur) =>
          Math.abs(cur.date - anchor) < Math.abs(best.date - anchor) ? cur : best,
        );
      }
      if (!pt) return null;
      return {
        politician: s.politician,
        party: s.party,
        odds: pt.odds,
        date: pt.date,
      };
    })
    .filter(Boolean)
    .sort((a, b) => b.odds - a.odds);
}

// Footer status text (errors get a CSS class).
function setStatus(message, isError = false) {
  els.status.textContent = message || "";
  els.status.classList.toggle("error", Boolean(isError));
}

// Fill the race <select> (Senate / House groups). Default Iowa Senate.
function populateDropdown(races, preferred = "Iowa") {
  els.raceSelect.innerHTML = "";
  for (const chamber of ["senate", "house"]) {
    const groupRaces = races.filter((r) => r.chamber === chamber);
    if (!groupRaces.length) continue;
    const group = document.createElement("optgroup");
    group.label = chamber === "house" ? "House" : "Senate";
    for (const race of groupRaces) {
      const opt = document.createElement("option");
      opt.value = race.key;
      opt.textContent = race.label;
      group.appendChild(opt);
    }
    els.raceSelect.appendChild(group);
  }
  const initial =
    races.find((r) => r.key === preferred && r.chamber === "senate") || races[0];
  if (initial) {
    els.raceSelect.value = initial.key;
    state.selected = initial.key;
  }
}

// ---- legend (checkboxes <-> data-series-key on the paths) ----
function renderLegend(series, { showSilver = false } = {}) {
  els.legend.innerHTML = "";

  // One legend checkbox; data-series-key matches the SVG path.
  function addToggle(key, color, label) {
    if (state.visible[key] === undefined) state.visible[key] = true;
    const item = document.createElement("label");
    item.className = "legend-item";
    item.dataset.seriesKey = key;
    item.style.color = color;
    item.classList.toggle("is-faded", !seriesVisible(key));

    const input = document.createElement("input");
    input.type = "checkbox";
    input.checked = seriesVisible(key);
    input.addEventListener("change", () => {
      setSeriesVisible(key, input.checked);
    });

    const swatch = document.createElement("span");
    swatch.className = "swatch";

    const text = document.createElement("span");
    text.textContent = label;

    item.appendChild(input);
    item.appendChild(swatch);
    item.appendChild(text);
    els.legend.appendChild(item);
  }

  for (const s of series) {
    addToggle(
      `poly:${s.politician}`,
      partyColor(s.party),
      `Polymarket${s.party ? ` (${s.party})` : ""}`,
    );
  }
  if (showSilver) {
    addToggle("silver:D", "var(--sdem)", "Silver Bulletin (D)");
    addToggle("silver:R", "var(--srep)", "Silver Bulletin (R)");
  }
}

// Group odds points into one line per candidate for the selected race.
function seriesForRace(raceKey) {
  const rows = state.points.filter((d) => d.state === raceKey);
  const byCandidate = d3.group(rows, (d) => d.politician);

  return Array.from(byCandidate, ([politician, values]) => {
    const sorted = values
      .map((d) => ({
        ...d,
        date: parseTime(d.timestamp),
      }))
      .filter((d) => d.date && d.odds != null)
      .sort((a, b) => a.date - b.date);

    return {
      politician,
      party: sorted[0]?.party || null,
      values: sorted,
    };
  }).sort((a, b) => {
    const aLast = a.values.at(-1)?.odds ?? -1;
    const bLast = b.values.at(-1)?.odds ?? -1;
    return bLast - aLast;
  });
}

// Headlines were collected for Senate races only.
function hasHeadlines(raceKey) {
  return state.races.find((race) => race.key === raceKey)?.chamber === "senate";
}

// Slide the headlines panel in/out (CSS grid on #workspace).
function setHeadlinesOpen(open) {
  els.workspace.classList.toggle("is-open", open);
  els.headlinesPanel.setAttribute("aria-hidden", open ? "false" : "true");
}

// Wait for the panel animation, then run fn (usually a chart redraw).
function afterLayout(fn) {
  // Wait for CSS grid/slide transition so chart width is final
  requestAnimationFrame(() => {
    requestAnimationFrame(() => {
      setTimeout(fn, 300);
    });
  });
}

// Close the panel and redraw the chart at full width.
function closeHeadlines() {
  state.selectedDay = null;
  setHeadlinesOpen(false);
  afterLayout(() => {
    if (state.selected) renderChart(state.selected);
  });
}

// ---- click a day -> headlines panel ----
function showHeadlinesForDay(dayDate) {
  const raceKey = state.selected;
  if (!hasHeadlines(raceKey)) return;

  state.selectedDay = dayDate;
  const key = dayKey(dayDate);
  const cell = state.headlines?.[raceKey]?.[key];
  const wasOpen = els.workspace.classList.contains("is-open");

  setHeadlinesOpen(true);
  const raceMeta = state.races.find((r) => r.key === raceKey);
  els.headlinesTitle.textContent = `${raceMeta?.label || raceKey} — ${formatDayLong(dayDate)}`;
  els.headlinesList.innerHTML = "";

  if (!cell || !(cell.headlines || []).length) {
    if (cell?.query) {
      els.headlinesQuery.textContent = `Search: ${cell.query}`;
      els.headlinesQuery.appendChild(document.createElement("br"));
    } else {
      els.headlinesQuery.textContent = "No pre-collected headlines for this day yet.";
    }
    els.headlinesEmpty.hidden = false;
    els.headlinesEmpty.textContent = state.headlines
      ? "No headlines found for this race/day (or still under the 4-item target)."
      : "Headlines data not loaded. Run: python collect_headlines.py";
  } else {
    els.headlinesEmpty.hidden = true;
    const chamberWord = raceMeta?.chamber === "house" ? "House" : "Senate";
    els.headlinesQuery.textContent = `\nSearch:\n\u00a0\u00a0\u00a0"${cell.query || `${chamberWord} ${raceKey}`}"`;
    els.headlinesQuery.appendChild(document.createElement("br"));

    for (const h of cell.headlines.slice(0, 5)) {
      const li = document.createElement("li");
      const a = document.createElement("a");
      a.href = h.url;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      a.textContent = h.title;
      const src = document.createElement("span");
      src.className = "source";
      src.textContent = h.source || "News";
      li.appendChild(a);
      li.appendChild(src);
      els.headlinesList.appendChild(li);
    }
  }

  const redraw = () => renderChart(raceKey);
  if (wasOpen) redraw();
  else afterLayout(redraw);
}

// ---- draw the line chart (d3.scaleTime, d3.line, join) ----
function renderChart(raceKey, silver = state.silver) {
  const series = seriesForRace(raceKey);
  const race = state.races.find((item) => item.key === raceKey);
  const chamber = race?.chamber === "house" ? "House" : "Senate";
  const namesByParty = new Map([
    ["D", new Set()],
    ["R", new Set()],
    ["I", new Set()],
  ]);
  for (const candidate of series) {
    const lastName = candidate.politician.split(" ").at(-1);
    if (lastName && namesByParty.has(candidate.party)) {
      namesByParty.get(candidate.party).add(lastName);
    }
  }
  const candidateNames = [...namesByParty.entries()]
    .flatMap(([party, names]) =>
      [...names].map((name) => `${name} (${party})`),
    )
    .join(" vs. ");
  els.chartTitle.textContent =
    `${raceKey} ${chamber}${candidateNames ? `: ${candidateNames}` : ""}`;

  // Silver csv has no Polymarket slug — match on the Democrat's last name.
  // avg_D / avg_R were scaled to 0–1 when we loaded the csv.
  const dem = series.find((s) => s.party === "D") || series[0];
  const d_lastname = (dem?.politician || "").split(" ").at(-1) || "";
  const silver_race = silver.filter((d) => d.d_name.includes(d_lastname));
  renderLegend(series, { showSilver: silver_race.length > 0 });

  els.chart.innerHTML = "";
  if (!series.length) {
    setStatus("No odds points for this race.");
    return;
  }
  setStatus("");

  const allPoints = series.flatMap((s) => s.values);
  const width = Math.max(280, els.chart.clientWidth || 640);
  const height = Math.max(200, els.chart.clientHeight || Math.round(width * 0.42));
  const margin = { top: 10, right: 8, bottom: 44, left: 52 };
  const innerWidth = width - margin.left - margin.right;
  const innerHeight = height - margin.top - margin.bottom;
  const lastPointDate = d3.max(allPoints, (d) => d.date);
  const chartEnd = dayStart(nextDay(dayKey(lastPointDate)));

  // d3.scaleTime: hover band uses the same ET days as the axis ticks.
  const x = d3
    .scaleTime()
    .domain([dayStart("2026-09-01"), chartEnd])
    .range([0, innerWidth]);

  const y = d3.scaleLinear().domain([0, 1]).nice().range([innerHeight, 0]);

  const svg = d3
    .select(els.chart)
    .append("svg")
    .attr("viewBox", `0 0 ${width} ${height}`)
    .attr("role", "img")
    .attr(
      "aria-label",
      `Polymarket odds over time for ${raceKey}`,
    );

  const g = svg
    .append("g")
    .attr("transform", `translate(${margin.left},${margin.top})`);

  g.append("g")
    .attr("class", "grid")
    .call(
      d3
        .axisLeft(y)
        .ticks(5)
        .tickSize(-innerWidth)
        .tickFormat(() => ""),
    );

  g.append("g")
    .attr("class", "axis")
    .attr("transform", `translate(0,${innerHeight})`)
    .call(
      d3
        .axisBottom(x)
        .tickValues(dayTicks(
          x.domain()[0],
          lastPointDate,
          8,
        ))

        .tickFormat(formatDayShort)
    );

  g.append("g")
    .attr("class", "axis")
    .call(
      d3
        .axisLeft(y)
        .ticks(5)
        .tickFormat((d) => `${Math.round(d * 100)}%`),
    );

  // axis titles (units on y)
  g.append("text")
    .attr("class", "axis-label")
    .attr("transform", "rotate(-90)")
    .attr("x", -innerHeight / 2)
    .attr("y", -40)
    .attr("text-anchor", "middle")
    .text("Win probability (%)");

  g.append("text")
    .attr("class", "axis-label")
    .attr("x", innerWidth / 2)
    .attr("y", innerHeight + 36)
    .attr("text-anchor", "middle")
    .text("Date (America/New_York)");

  const line = d3
    .line()
    .defined((d) => d.odds != null)
    .x((d) => x(d.date))
    .y((d) => y(d.odds))
    .curve(d3.curveLinear);

  const slineD = d3
    .line()
    .defined((d) => d.d_prob != null)
    .x((d) => x(d.date))
    .y((d) => y(d.d_prob))
    .curve(d3.curveLinear);

  const slineR = d3
    .line()
    .defined((d) => d.r_prob != null)
    .x((d) => x(d.date))
    .y((d) => y(d.r_prob))
    .curve(d3.curveLinear);

  if (silver_race.length) {
    g.append("path")
      .datum(silver_race)
      .attr("class", "candidate-line")
      .attr("data-series-key", "silver:D")
      .attr("stroke", "var(--sdem)")
      .attr("d", slineD);

    g.append("path")
      .datum(silver_race)
      .attr("class", "candidate-line")
      .attr("data-series-key", "silver:R")
      .attr("stroke", "var(--srep)")
      .attr("d", slineR);
  }

  const lines = g.append("g").attr("class", "lines");

  lines
    .selectAll("path.candidate-line")
    .data(series)
    .join("path")
    .attr("class", "candidate-line")
    .attr("data-series-key", (d) => `poly:${d.politician}`)
    .attr("stroke", (d) => partyColor(d.party))
    .attr("d", (d) => line(d.values));

  applySeriesVisibility();

  const dayBand = g
    .append("rect")
    .attr("class", "day-band")
    .attr("y", 0)
    .attr("height", innerHeight)
    .style("opacity", 0);

  const guide = g
    .append("line")
    .attr("class", "guide-rule")
    .attr("y1", 0)
    .attr("y2", innerHeight)
    .style("opacity", 0);

  // Vertical band on the hovered/clicked ET day.
  function placeGuide(day, { pinned = false } = {}) {
    const { start, end, mid } = dayRange(day);
    const xPos = x(start);
    const x0 = Math.max(0, x(start));
    const x1 = Math.min(innerWidth, x(end));

    if (x1 <= 0 || x0 >= innerWidth) {
      guide.style("opacity", 0);
      dayBand.style("opacity", 0);
      return null;
    }

    guide
      .attr("x1", Math.min(innerWidth, Math.max(0, xPos)))
      .attr("x2", Math.min(innerWidth, Math.max(0, xPos)))
      .classed("is-pinned", pinned)
      .style("opacity", 1);

    if (x1 > x0) {
      dayBand.attr("x", x0).attr("width", x1 - x0).style("opacity", 1);
    } else {
      dayBand.style("opacity", 0);
    }
    return xPos;
  }

  // Keep pinned day visible after redraws (e.g. race change / resize)
  if (state.selectedDay) {
    placeGuide(state.selectedDay, { pinned: true });
  }

  // Fill #tooltip with Polymarket + Silver numbers for that day.
  function showTooltip(event, day) {
    const rows = oddsForDay(series, day);
    if (!rows.length) return;
    const headlineCta = hasHeadlines(raceKey)
      ? '<div class="cta">Click to view news headlines</div>'
      : "";

    placeGuide(day, {
      pinned:
        state.selectedDay &&
        dayKey(state.selectedDay) === dayKey(day),
    });

    const partyOrder = { D: 0, R: 1, I: 2 };
    const polyRows = rows
      .slice()
      .sort(
        (a, b) =>
          (partyOrder[a.party] ?? 9) - (partyOrder[b.party] ?? 9),
      )
      .map((r) => {
        const label = r.party ? `Polymarket (${r.party})` : "Polymarket";
        return `
        <div class="row">
          <span class="name" style="color:${partyColor(r.party)}">
            <span class="dot"></span>${label}
          </span>
          <strong>${formatOdds(r.odds)}</strong>
        </div>`;
      })
      .join("");

    const key = dayKey(day);
    const silverOnDay = silver_race.filter((d) => dayKey(d.date) === key);
    let silverPt = null;
    if (silverOnDay.length) {
      const anchor = dayRange(day).end.getTime();
      silverPt = silverOnDay.reduce((best, cur) =>
        Math.abs(cur.date - anchor) < Math.abs(best.date - anchor) ? cur : best,
      );
    }

    const silverRows = silverPt
      ? [
          silverPt.d_prob != null
            ? `
        <div class="row">
          <span class="name" style="color:var(--sdem)">
            <span class="dot"></span>Silver Bulletin (D)
          </span>
          <strong>${formatOdds(silverPt.d_prob)}</strong>
        </div>`
            : "",
          silverPt.r_prob != null
            ? `
        <div class="row">
          <span class="name" style="color:var(--srep)">
            <span class="dot"></span>Silver Bulletin (R)
          </span>
          <strong>${formatOdds(silverPt.r_prob)}</strong>
        </div>`
            : "",
        ].join("")
      : "";

    els.tooltip.innerHTML = `
      <div class="when">${formatDayLong(day)}</div>
      ${headlineCta}
      ${polyRows}
      ${silverRows}
    `;
    els.tooltip.classList.add("visible");

    const pad = 14;
    const tw = els.tooltip.offsetWidth || 200;
    const th = els.tooltip.offsetHeight || 80;
    let left = event.clientX + pad;
    let top = event.clientY - th - pad;
    if (left + tw > window.innerWidth - 8) left = event.clientX - tw - pad;
    if (top < 8) top = event.clientY + pad;
    els.tooltip.style.left = `${left}px`;
    els.tooltip.style.top = `${top}px`;
  }

  // Hide tooltip; keep the band if the day is pinned from a click.
  function hideTooltip() {
    els.tooltip.classList.remove("visible");
    if (state.selectedDay) {
      placeGuide(state.selectedDay, { pinned: true });
    } else {
      guide.style("opacity", 0);
      dayBand.style("opacity", 0);
    }
  }

  g.append("rect")
    .attr("class", "overlay")
    .attr("width", innerWidth)
    .attr("height", innerHeight)
    .on("mousemove", (event) => {
      const [mx] = d3.pointer(event);
      const day = dayRange(x.invert(mx)).mid;
      showTooltip(event, day);
    })
    .on("mouseleave", hideTooltip)
    .on("click", (event) => {
      const [mx] = d3.pointer(event);
      const day = dayRange(x.invert(mx)).mid;
      placeGuide(day, { pinned: true });
      if (hasHeadlines(raceKey)) showHeadlinesForDay(day);
    });
}

// Redraw after the window size changes.
function onResize() {
  if (state.selected) renderChart(state.selected);
}


// ---- load data (d3.json / d3.csv) then first paint ----
async function main() {
  setStatus("Loading Polymarket Senate odds…");
  try {
    const [oddsPayloads, headlinePayloads] = await Promise.all([
      Promise.all(ODDS_URLS.map((url) => d3.json(url).catch(() => null))),
      Promise.all(HEADLINE_URLS.map((url) => d3.json(url).catch(() => null))),
    ]);

    const oddsLoaded = oddsPayloads.filter(Boolean);
    if (!oddsLoaded.length) {
      throw new Error("No odds files loaded");
    }

    // Silver avg_* is like 48.1 (percent). Divide to 0–1 so it shares the y-scale.
    state.silver = await d3.csv("../data/silver_bulletin.csv", d=> ({
      date: dayStart(d.date),
      id: d.id,
      chamber: d.group,
      d_name: d.cand_D,
      r_name: d.cand_R,
      d_prob: +Math.round(10 * d.avg_D) / 1000,
      r_prob: +Math.round(10 * d.avg_R) / 1000,
    }));

    state.points = oddsLoaded.flatMap((payload) => payload.points || []);
    state.races = buildRaceIndex(state.points);
    state.headlines = {};
    for (const payload of headlinePayloads) {
      Object.assign(state.headlines, payload?.races || {});
    }
    if (!Object.keys(state.headlines).length) state.headlines = null;

    populateDropdown(state.races, "Iowa");
    // wait one frame so #chart has a real width/height
    requestAnimationFrame(() => renderChart(state.selected));

    if (!state.headlines) {
      setStatus(
        "Odds loaded. Headlines not found yet — run python collect_headlines.py",
      );
    }

    els.raceSelect.addEventListener("change", () => {
      state.selected = els.raceSelect.value;
      if (state.selectedDay) {
        if (hasHeadlines(state.selected)) {
          showHeadlinesForDay(state.selectedDay);
        } else {
          closeHeadlines();
        }
      } else {
        renderChart(state.selected);
      }
    });

    els.headlinesClose.addEventListener("click", closeHeadlines);
    window.addEventListener("keydown", (event) => {
      if (event.key === "Escape") closeHeadlines();
    });

    // debounce resize so we don't redraw on every pixel (common D3 pattern)
    let resizeTimer = null;
    window.addEventListener("resize", () => {
      clearTimeout(resizeTimer);
      resizeTimer = setTimeout(onResize, 150);
    });
  } catch (err) {
    console.error(err);
    setStatus(
      "Could not load data. Serve the repo over HTTP from the project root, then open /viz/.",
      true,
    );
  }
}

main();
