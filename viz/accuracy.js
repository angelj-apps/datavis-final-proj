/* global d3 */

// “Who was right longer” - ~330 loc. Two horizontal strips per race
// (Silver Bulletin, then Polymarket). Colored runs = that source’s favorite
// (higher D vs R) matched the resolved winner that day.
//
// Roughly what the lines are doing:
//   loadAccuracyData  - join silver csv, odds json, and race_results_2026.json
//                         into per-day D/R maps for each race
//   forecastRuns      - for each day, correct / incorrect / missing; merge
//                         adjacent days with the same status into one rect
//   renderAccuracyChart - labels, d3 scales, draw segments, axis, tooltips
//   constants         - state names, day list Sep 1–Nov 3, layout spacing
//
// Paired with the main odds chart in app.js; Nov 2 bars are in difference.js.

const START = "2026-09-01";
const END = "2026-11-03";
const STATE_NAMES = {
  AK: "Alaska",
  FL: "Florida",
  IA: "Iowa",
  KS: "Kansas",
  KY: "Kentucky",
  ME: "Maine",
  MI: "Michigan",
  MT: "Montana",
  NC: "North Carolina",
  NY: "New York",
  OH: "Ohio",
  PA: "Pennsylvania",
  TX: "Texas",
  VA: "Virginia",
};
const TRACKS = [
  { key: "silver" },
  { key: "poly" },
];
const DAYS = d3.utcDay
  .range(new Date(`${START}T00:00:00Z`), new Date("2026-11-04T00:00:00Z"))
  .map(d3.utcFormat("%Y-%m-%d"));
const DATE_FORMAT = d3.utcFormat("%b %-d");

// Lookup key for one race on one calendar day.
function mapKey(race, day) {
  return `${race}|${day}`;
}

// ---- load csv/json, key forecasts by "race|YYYY-MM-DD" ----
function loadAccuracyData() {
  return Promise.all([
    d3.csv("../data/silver_bulletin.csv"),
    d3.json("../data/senate_odds_history.json"),
    d3.json("../data/house_odds_history.json"),
    d3.json("../data/race_results_2026.json"),
  ]).then(([silverRows, senate, house, results]) => {
    const races = new Map();
    const silver = new Map();
    const poly = new Map();

    for (const row of silverRows) {
      const [stateCode, suffix] = row.id.split("_").at(-1).split("-");
      const isSenate = row.group === "Senate";
      const state = STATE_NAMES[stateCode];
      const race = isSenate
        ? state
        : `${stateCode}-${suffix.padStart(2, "0")}`;
      const label = isSenate
        ? `${state} Senate`
        : `${state} House - ${Number(suffix)}`;
      races.set(race, {
        key: race,
        label,
        chamber: row.group,
        candidates: {
          D: { name: row.cand_D, party: row.party_D },
          R: { name: row.cand_R, party: row.party_R },
        },
      });

      if (row.date >= START && row.date <= END) {
        silver.set(mapKey(race, row.date), {
          D: row.avg_D === "" ? null : Number(row.avg_D),
          R: row.avg_R === "" ? null : Number(row.avg_R),
        });
      }
    }

    for (const point of [...senate.points, ...house.points]) {
      const day = point.timestamp.slice(0, 10);
      if (!["D", "R"].includes(point.party) || day < START || day > END) {
        continue;
      }
      const key = mapKey(point.state, day);
      const forecast = poly.get(key) || {};
      forecast[point.party] = Number(point.odds);
      poly.set(key, forecast);
    }

    return {
      races: [...races.values()],
      silver,
      poly,
      results: results.races,
    };
  });
}

// Merge consecutive days with the same status into one rectangle.
// Correct = that day's favorite matches race_results_2026.json.
// Optional: treat Polymarket as missing when Silver has no number that day.
function forecastRuns(race, track, data, grayPolyWhenSilverMissing) {
  const runs = [];
  for (const day of DAYS) {
    const forecasts = data[track.key].get(mapKey(race.key, day));
    const hasForecast = forecasts?.D != null && forecasts?.R != null;
    const side =
      hasForecast && forecasts.D !== forecasts.R
        ? forecasts.D > forecasts.R
          ? "D"
          : "R"
        : null;
    const status = !hasForecast
      ? "missing"
      : side === data.results[race.key]
        ? "correct"
        : "incorrect";
    const silverForecast = data.silver.get(mapKey(race.key, day));
    const displayStatus =
      grayPolyWhenSilverMissing &&
      track.key === "poly" &&
      (silverForecast?.D == null || silverForecast?.R == null)
        ? "missing"
        : status;
    const previous = runs.at(-1);

    if (previous?.status === displayStatus) {
      previous.to = day;
    } else {
      runs.push({
        race,
        track,
        status: displayStatus,
        from: day,
        to: day,
      });
    }
  }
  return runs;
}

// Y positions: Senate header, then races, then House.
function layoutRows(races) {
  const headers = [];
  const rows = [];
  let y = 0;
  let chamber;

  for (const race of races) {
    if (race.chamber !== chamber) {
      if (chamber) y += 14;
      headers.push({ label: race.chamber, y });
      y += 24;
      chamber = race.chamber;
    }
    rows.push({ ...race, y });
    y += 28;
  }
  return { headers, rows, height: y };
}

// Axis tick like "Sep 1".
function dateLabel(day) {
  return DATE_FORMAT(new Date(`${day}T00:00:00Z`));
}

// Race name, candidates, and actual winner on hover.
function showTooltip(event, race, results) {
  const tooltip = document.querySelector("#tooltip");
  const label = (candidate) => `${candidate.name} (${candidate.party})`;
  const candidates = ["D", "R"].map((party) => label(race.candidates[party]));

  tooltip.replaceChildren();
  const title = document.createElement("div");
  title.className = "when";
  title.textContent = race.label;
  const candidateDetails = document.createElement("div");
  candidateDetails.textContent = `Candidates: ${candidates.join(" vs ")}`;
  const winnerDetails = document.createElement("div");
  winnerDetails.textContent = `Actual winner: ${label(
    race.candidates[results[race.key]],
  )}`;
  tooltip.append(title, candidateDetails, winnerDetails);
  tooltip.classList.add("visible");

  const left = Math.min(event.clientX + 14, window.innerWidth - tooltip.offsetWidth - 8);
  const top = Math.max(8, event.clientY - tooltip.offsetHeight - 14);
  tooltip.style.left = `${left}px`;
  tooltip.style.top = `${top}px`;
}

// ---- draw strips (d3.scaleLinear + join rects) ----
function renderAccuracyChart(data) {
  const host = document.querySelector("#accuracy-chart");
  host.replaceChildren();

  const width = Math.max(320, host.clientWidth || 640);
  const labelWidth = 210;
  const top = 14;
  const axisHeight = 42;
  const { headers, rows, height: rowsHeight } = layoutRows(data.races);
  const height = top + rowsHeight + axisHeight;
  const plotWidth = width - labelWidth - 24;
  const dayIndex = new Map(DAYS.map((day, i) => [day, i]));
  const x = d3.scaleLinear().domain([0, DAYS.length]).range([0, plotWidth]);
  const grayPolyWhenSilverMissing = document.querySelector(
    "#gray-poly-without-silver",
  ).checked;
  const ticks = DAYS.filter(
    (_, i) => i % 11 === 0 || i === DAYS.length - 1,
  ).map((day) => dayIndex.get(day));
  const svg = d3
    .select(host)
    .append("svg")
    .attr("viewBox", `0 0 ${width} ${height}`)
    .attr("role", "img")
    .attr(
      "aria-label",
      "Daily forecasts compared with the resolved winner of each race",
    );
  const labels = svg.append("g").attr("transform", `translate(14,${top})`);

  labels
    .selectAll(".group-header")
    .data(headers)
    .join("text")
    .attr("class", "group-header")
    .attr("y", (d) => d.y + 16)
    .text((d) => d.label);
  labels
    .selectAll(".race-label")
    .data(rows)
    .join("text")
    .attr("class", "race-label")
    .attr("y", (d) => d.y + 17)
    .text((d) => d.label);
  const plot = svg
    .append("g")
    .attr("transform", `translate(${labelWidth},${top})`);
  plot
    .append("g")
    .attr("class", "grid")
    .call(
      d3
        .axisTop(x)
        .tickValues(ticks)
        .tickSize(-rowsHeight)
        .tickFormat(() => ""),
    );

  const runs = rows.flatMap((race) =>
    TRACKS.flatMap((track, i) =>
      forecastRuns(race, track, data, grayPolyWhenSilverMissing).map(
        (run) => ({
          ...run,
          y: race.y + 5 + i * 9,
        }),
      ),
    ),
  );
  plot
    .selectAll(".accuracy-segment")
    .data(runs)
    .join("rect")
    .attr(
      "class",
      (d) => `accuracy-segment accuracy-${d.status} accuracy-${d.track.key}`,
    )
    .attr("x", (d) => x(dayIndex.get(d.from)))
    .attr("y", (d) => d.y)
    .attr(
      "width",
      (d) => x(dayIndex.get(d.to) + 1) - x(dayIndex.get(d.from)),
    )
    .attr("height", 4)
    .attr("pointer-events", "none");

  plot
    .append("line")
    .attr("class", "y-axis")
    .attr("y2", rowsHeight);
  plot
    .append("g")
    .attr("class", "axis")
    .attr("transform", `translate(0,${rowsHeight + 8})`)
    .call(
      d3
        .axisBottom(x)
        .tickValues(ticks)
        .tickFormat((day) => dateLabel(DAYS[Math.floor(day)])),
    );
  svg
    .append("text")
    .attr("class", "axis-label")
    .attr("x", labelWidth + plotWidth / 2)
    .attr("y", height)
    .attr("text-anchor", "middle")
    .text("Date (Sep 1 – Nov 3, 2026)");

  svg
    .selectAll(".race-label")
    .data(rows)
    .join("rect")
    .attr("class", "race-label")
    .attr("x", 0)
    .attr("y", (d) => top + d.y)
    .attr("width", width)
    .attr("height", 23)
    .attr("fill", "transparent")
    .attr("pointer-events", "all")
    .on("mousemove", (event, race) => showTooltip(event, race, data.results))
    .on("mouseleave", () =>
      document.querySelector("#tooltip").classList.remove("visible"),
    );
}

// debounce resize; redraw when the gray-poly checkbox changes
const accuracyHost = document.querySelector("#accuracy-chart");
const grayPolyToggle = document.querySelector("#gray-poly-without-silver");
let accuracyData;
loadAccuracyData()
  .then((data) => {
    accuracyData = data;
    renderAccuracyChart(data);
    grayPolyToggle.addEventListener("change", () => renderAccuracyChart(data));
    let resizeTimer;
    window.addEventListener("resize", () => {
      clearTimeout(resizeTimer);
      resizeTimer = setTimeout(() => renderAccuracyChart(accuracyData), 150);
    });
  })
  .catch((error) => {
    console.error("Could not load forecast accuracy chart:", error);
    accuracyHost.textContent = `Unable to load forecast accuracy chart: ${error.message}`;
  });
