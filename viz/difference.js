/* global d3 */

// Nov 2 snapshot: two bars per race (Silver vs Polymarket), D minus R.
// Numbers are typed in below — not pulled live from the history json.

const DIFFERENCE_DATA = [
  { race: "Alaska Senate", chamber: "senate", silver: 2.63, poly: 45 },
  { race: "Iowa Senate", chamber: "senate", silver: 0.7, poly: 0.5 },
  { race: "Kansas Senate", chamber: "senate", silver: 3.31, poly: 23 },
  { race: "Maine Senate", chamber: "senate", silver: 4, poly: 46 },
  { race: "Michigan Senate", chamber: "senate", silver: 4.73, poly: 57 },
  { race: "Ohio Senate", chamber: "senate", silver: 2.96, poly: 43 },
  { race: "Texas Senate", chamber: "senate", silver: 3.46, poly: 46 },
  { race: "Florida House - 22", chamber: "house", silver: 0.23, poly: 51 },
  { race: "Iowa House - 2", chamber: "house", silver: 2.26, poly: 43.5 },
  { race: "Kentucky House - 6", chamber: "house", silver: 2.7, poly: 10 },
  { race: "Michigan House - 4", chamber: "house", silver: -0.42, poly: 19 },
  { race: "Michigan House - 7", chamber: "house", silver: 5.63, poly: 57 },
  { race: "Montana House - 1", chamber: "house", silver: 4, poly: 17 },
  { race: "North Carolina House - 1", chamber: "house", silver: 6.1, poly: 74 },
  { race: "New York House - 17", chamber: "house", silver: 1.13, poly: 15 },
  { race: "Ohio House - 7", chamber: "house", silver: 6.34, poly: 72.5 },
  { race: "Pennsylvania House - 8", chamber: "house", silver: 3.93, poly: 75 },
  { race: "Texas House - 15", chamber: "house", silver: 8.25, poly: 75 },
  { race: "Texas House - 35", chamber: "house", silver: -0.1, poly: 44 },
  { race: "Virginia House - 1", chamber: "house", silver: -0.56, poly: 29 },
];

const DIFFERENCE_SERIES = [
  {
    key: "silver",
    color: "var(--sdem)",
    value: (d) => d.silver,
  },
  {
    key: "poly",
    color: "var(--rep)",
    value: (d) => d.poly,
  },
];

const ROW_H = 25;
const BAR_H = 5;
const BAR_GAP = 3;
const HEADER_H = 26;
const GROUP_GAP = 18;
const TOP = 14;
const AXIS_H = 48;
const LABEL_W = 150;
const PAD_R = 48;

// Stack Senate then House rows and return y for each bar group.
function layoutDifferenceRows(rows) {
  const items = [];
  let y = 0;
  let current = null;
  for (const row of rows) {
    if (row.chamber !== current) {
      if (current !== null) y += GROUP_GAP;
      items.push({
        header: true,
        label: row.chamber === "senate" ? "Senate" : "House",
        y,
      });
      y += HEADER_H;
      current = row.chamber;
    }
    items.push({ ...row, header: false, y });
    y += ROW_H;
  }
  return { items, bodyHeight: y };
}

// Show Silver and Polymarket D−R values for the hovered race.
function showDifferenceTooltip(event, race) {
  const tooltip = els.tooltip;
  tooltip.replaceChildren();

  const title = document.createElement("div");
  title.className = "when";
  title.textContent = race.race;
  tooltip.appendChild(title);

  for (const series of DIFFERENCE_SERIES) {
    const row = document.createElement("div");
    row.className = "row";

    const name = document.createElement("span");
    name.className = "name";
    name.style.color = series.color;
    name.textContent = series.key === "silver" ? "Silver Bulletin" : "Polymarket";

    const value = document.createElement("span");
    value.textContent = `${d3.format("+.2f")(series.value(race))}%`;

    row.append(name, value);
    tooltip.appendChild(row);
  }

  tooltip.classList.add("visible");
  const pad = 14;
  const tooltipWidth = tooltip.offsetWidth || 200;
  const tooltipHeight = tooltip.offsetHeight || 80;
  let left = event.clientX + pad;
  let top = event.clientY - tooltipHeight - pad;
  if (left + tooltipWidth > window.innerWidth - 8) {
    left = event.clientX - tooltipWidth - pad;
  }
  if (top < 8) top = event.clientY + pad;
  tooltip.style.left = `${left}px`;
  tooltip.style.top = `${top}px`;
}

// Hide the Nov 2 chart tooltip.
function hideDifferenceTooltip() {
  els.tooltip.classList.remove("visible");
}

// ---- horizontal bars (d3.scaleLinear, join rects) ----
function renderDifferenceChart() {
  const host = document.querySelector("#difference-chart");
  host.innerHTML = "";

  const width = Math.max(280, els.chart.clientWidth || 640);
  const { items, bodyHeight } = layoutDifferenceRows(DIFFERENCE_DATA);
  const height = TOP + bodyHeight + AXIS_H;
  const plotWidth = width - LABEL_W - PAD_R;
  const rows = items.filter((d) => !d.header);
  const headers = items.filter((d) => d.header);

  const x = d3
    .scaleLinear()
    .domain([-8, 80])
    .range([0, plotWidth]);
  const tickValues = x.ticks(6).filter((value) => value !== 0);

  const svg = d3
    .select(host)
    .append("svg")
    .attr("viewBox", `0 0 ${width} ${height}`)
    .attr("role", "img")
    .attr(
      "aria-label",
      "Side-by-side horizontal bars of Silver Bulletin and Polymarket for each race",
    );

  const labels = svg.append("g").attr("transform", `translate(20,${TOP})`);
  labels
    .selectAll("text.group-header")
    .data(headers)
    .join("text")
    .attr("class", "group-header")
    .attr("x", 0)
    .attr("y", (d) => d.y + HEADER_H - 8)
    .text((d) => d.label);
  labels
    .selectAll("text.race-label")
    .data(rows)
    .join("text")
    .attr("class", "race-label")
    .attr("y", (d) => d.y + ROW_H / 2 + 4)
    .text((d) => d.race);

  const plot = svg
    .append("g")
    .attr("transform", `translate(${LABEL_W},${TOP})`);
  plot
    .append("g")
    .attr("class", "grid")
    .call(
      d3
        .axisTop(x)
        .tickValues(tickValues)
        .tickSize(-bodyHeight)
        .tickFormat(() => ""),
    );
  plot
    .append("line")
    .attr("class", "zero")
    .attr("x1", x(0))
    .attr("x2", x(0))
    .attr("y1", -4)
    .attr("y2", bodyHeight);

  const groupHeight =
    DIFFERENCE_SERIES.length * BAR_H +
    (DIFFERENCE_SERIES.length - 1) * BAR_GAP;
  DIFFERENCE_SERIES.forEach((series, index) => {
    const barY = (d) =>
      d.y +
      (ROW_H - groupHeight) / 2 +
      index * (BAR_H + BAR_GAP);

    plot
      .selectAll(`rect.bar-${series.key}`)
      .data(rows)
      .join("rect")
      .attr("class", `bar bar-${series.key}`)
      .attr("fill", series.color)
      .attr("x", (d) => Math.min(x(0), x(series.value(d))))
      .attr("y", barY)
      .attr("width", (d) => Math.abs(x(series.value(d)) - x(0)))
      .attr("height", BAR_H)
      .attr("rx", 2);
  });

  plot
    .selectAll("rect.row-hitbox")
    .data(rows)
    .join("rect")
    .attr("class", "row-hitbox")
    .attr("x", 20 - LABEL_W)
    .attr("y", (d) => d.y)
    .attr("width", LABEL_W - 20 + plotWidth)
    .attr("height", ROW_H)
    .attr("fill", "transparent")
    .attr("pointer-events", "all")
    .on("mousemove", showDifferenceTooltip)
    .on("mouseleave", hideDifferenceTooltip);

  plot
    .append("g")
    .attr("class", "axis")
    .attr("transform", `translate(0,${bodyHeight+7})`)
    .call(d3.axisBottom(x).tickValues(tickValues));

  svg
    .append("text")
    .attr("class", "axis-label")
    .attr("x", LABEL_W + plotWidth / 2)
    .attr("y", TOP + bodyHeight + AXIS_H - 4)
    .attr("text-anchor", "middle")
    .text("Democrat minus Republican (percentage points)");
}

renderDifferenceChart();
// redraw on resize (debounced)
let differenceResizeTimer = null;
window.addEventListener("resize", () => {
  clearTimeout(differenceResizeTimer);
  differenceResizeTimer = setTimeout(renderDifferenceChart, 150);
});
