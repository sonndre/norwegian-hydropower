"use strict";

const get = id => document.getElementById(id);
const put = (id, value) => { get(id).textContent = value; };
const evidence = JSON.parse(get("evidence").textContent);
const whole = x => x.toLocaleString("en-GB");
const number = x => x.toLocaleString("en-GB", {minimumFractionDigits:2, maximumFractionDigits:2});
const cash = ticks => (ticks < 0 ? "−" : "") + number(Math.abs(ticks) / 10000);
const diff = ticks => (ticks > 0 ? "+" : "") + cash(ticks) + " NOK";
const tone = ticks => ticks > 0 ? "var(--gain)" : ticks < 0 ? "var(--loss)" : "var(--muted)";
const label = x => x[0].toUpperCase() + x.slice(1);
const date = (iso, year = true) => new Date(iso).toLocaleDateString("en-GB",
  {day:"numeric", month:"short", year:year ? "numeric" : undefined, timeZone:"UTC"});
function span(p) {
  if (p.days === 1) return date(p.start);
  if (p.start.slice(0, 7) === p.end.slice(0, 7)) return Number(p.start.slice(-2)) + "–" + date(p.end);
  return date(p.start, p.start.slice(0, 4) !== p.end.slice(0, 4)) + " – " + date(p.end);
}
let report, sample, bars, position;

// The two-day storage shift is a comparison with Fixed, not the forecast score benchmark.
const januaryShift = p => p.start === "2025-01-28" && p.end === "2025-01-29" &&
  p.right === "fixed" && (p.left === "scenario" || p.left === "mean");

function draw() {
  const plot = get("plot");
  plot.replaceChildren();
  const {rows, best, worst} = report;
  const max = Math.max(rows[best].difference_ticks, -rows[worst].difference_ticks);
  const step = max > 50000000 ? 50000000 : 10000000;
  const limit = x => Math.max(1, Math.ceil(x / step)) * step;
  const high = limit(rows[best].difference_ticks), low = limit(-rows[worst].difference_ticks);
  const y = x => 100 * (high - x) / (high + low);
  const interval = (high + low) / step > 7 ? 2 * step : step;
  for (let tick = Math.floor(high / interval) * interval; tick >= -low; tick -= interval) {
    const line = document.createElement("div");
    line.className = tick ? "line" : "line zero";
    line.style.top = y(tick) + "%";
    line.innerHTML = "<span>" + (tick ? whole(tick / 10000) : "0") + "</span>";
    plot.append(line);
  }
  bars = rows.map((p, i) => {
    const b = document.createElement("button");
    b.className = "bar";
    b.tabIndex = -1; // The range input exposes all periods to keyboard users.
    const x = p.difference_ticks;
    b.title = span(p) + " · " + diff(x);
    b.setAttribute("aria-label", b.title);
    const bar = document.createElement("i");
    b.style.color = tone(x);
    bar.style.background = tone(x);
    bar.style.height = "max(2px," + Math.abs(y(x) - y(0)) + "%)";
    if (x > 0) bar.style.bottom = (100 - y(0)) + "%";
    else bar.style.top = x < 0 ? y(0) + "%" : "calc(" + y(0) + "% - 1px)";
    b.append(bar);
    b.onclick = () => selectPeriod(i);
    plot.append(b);
    return b;
  });
  const index = rows.findIndex(januaryShift);
  if (index >= 0) {
    const note = document.createElement("div");
    note.className = "annotation";
    note.style.right = "calc(" + (100 - 100 * index / rows.length) + "% + var(--leader))";
    note.style.top = y(rows[index].difference_ticks * 0.79) + "%";
    note.style.transform = "translateY(-50%)";
    note.innerHTML = "28–29 January<b>" + diff(rows[index].difference_ticks) + "</b>";
    plot.append(note);
  }
}

function selectPeriod(i) {
  position = i;
  const p = report.rows[i], length = report.rows.length;
  bars.forEach((b, k) => b.setAttribute("aria-pressed", String(k === i)));
  get("slider").value = i + 1;
  get("slider").setAttribute("aria-valuetext", bars[i].title);
  put("position", (i + 1) + " / " + length);
  get("prev").disabled = i === 0;
  get("next").disabled = i === length - 1;
  put("dates", span(p));
  put("delta", diff(p.difference_ticks));
  get("delta").style.color = tone(p.difference_ticks);
  put("volume", "Each plan sold " + whole(p.mwh_each) + " MWh, starting with " +
    p.opening + " MWh in storage and ending with " + p.closing + " MWh.");
  const policies = [p.left, p.right];
  get("sales").innerHTML = policies.map((name, k) =>
    "<div class='sale'>" + label(name) + "<b>" + cash(k ? p.rightCash : p.leftCash) +
    " NOK</b></div>").join("");
  const remainder = report.total - p.difference_ticks;
  const otherPeriods = "Across the other " + (length - 1) + " periods, ";
  put("concentration", otherPeriods + (remainder === 0 ? "the schedules tied." :
    label(p.left) + " earned " + cash(Math.abs(remainder)) +
    (remainder > 0 ? " NOK more than " : " NOK less than ") + label(p.right) + "."));
  get("head").innerHTML = '<tr><th scope="col">Day</th>' + policies.map(name =>
    '<th scope="col">' + label(name) + " · NOK</th>").join("") + "</tr>";
  const [a, b] = policies.map(name => sample.daily.filter(d =>
    d.policy === name && d.day >= p.start && d.day <= p.end));
  get("dispatch").hidden = !januaryShift(p);
  if (januaryShift(p)) {
    const shifted = a[0].closing_mwh - b[0].closing_mwh;
    put("dispatch", label(p.left) + " held back " + shifted + " MWh more than Fixed on 28 January. " +
      "It gave up " + cash(b[0].cash_ticks - a[0].cash_ticks) + " NOK that day and recovered only " +
      cash(a[1].cash_ticks - b[1].cash_ticks) + " NOK the next day.");
  }
  get("days").innerHTML = a.map((d, j) => "<tr><td>" + date(d.day, false) + "</td>" +
    [d, b[j]].map(r => "<td>" + cash(r.cash_ticks) + "<small>" + r.mwh +
      " MWh</small></td>").join("") + "</tr>").join("");
}

function explain(m, left, right) {
  const windowName = get("season").value;
  const periods = {winter: "In winter 2024–25", summer: "In summer 2024", dependence: "From May to September 2025"};
  const relativeTo = policy => {
    const gap = m[left + "_ticks"] - m[policy + "_ticks"];
    if (gap === 0) return "the same as " + label(policy);
    return cash(Math.abs(gap)) + (gap > 0 ? "&nbsp;NOK more than " : "&nbsp;NOK less than ") + label(policy);
  };
  // Lead with the selected comparison. Each forecast score has its own benchmark.
  const lead = periods[windowName] + ", " + label(left) + " earned <strong>" + relativeTo(right) + "</strong>";
  let story = lead + ".";
  const score = m.crps_x2744 / (2744 * 10000 * m.hours);
  if (windowName === "dependence") {
    const denominator = BigInt(m.hours / 24 * 276) * 1960000n ** 2n;
    const decimal = value => Number((BigInt(value) * 100n + denominator / 2n) / denominator) / 100;
    if (right === "shuffled") {
      story += " Both used the same 14 prices for each hour. Only the way prices were paired across hours changed. Fixed beat both.";
    }
    put("scores", "Scenario and Shuffled both scored " + number(score) + " NOK/MWh on hourly CRPS. The variogram score compares " +
      "absolute price spreads across all pairs of hours with the next forecast. Scenario scored " +
      number(decimal(m.scenario_vs)) + " and Shuffled " + number(decimal(m.shuffled_vs)) +
      " (NOK/MWh)². Lower is better.");
    put("limits", "Given the same starting stock, Scenario and Shuffled chose different targets " + m.changed +
      " times. The next forecast favoured Scenario " + m.supported +
      " times. Fixed earned " + cash(m.fixed_ticks - m.scenario_ticks) + " NOK more than Scenario. " +
      "Only one shuffle was tested, chosen before retrieving prices.");
  } else {
    const point = m.point_ticks / (10000 * m.hours);
    const pct = (100 * (1 - score / point)).toFixed(1);
    if (left === "scenario") {
      const other = right === "fixed" ? "mean" : "fixed";
      story = lead + " and " + relativeTo(other) + ". Yet Scenario predicted the next forecast update " +
        "more accurately than Mean (" + pct + "% lower CRPS).";
    }
    put("scores", "Across " + whole(m.hours) + " hours, Scenario scored " + number(score) +
      " NOK/MWh and Mean scored " + number(point) + ". Given the same starting stock, Scenario and Mean chose different targets " +
      m.changed + " times. The next forecast supported Scenario’s choice " + m.supported +
      " times. Fixed earned " + cash(m.fixed_ticks - m.scenario_ticks) + " NOK more than Scenario. " +
      "Revenue depends on prices at delivery and which hours the schedule changed.");
    put("limits", windowName === "winter" ?
      "The winter protocol and opening schedules were saved before retrieving delivery prices. The primary comparison is Scenario against Fixed." :
      "Summer is an exploratory reference. The historical windows differ in length and dates, so they cannot isolate a seasonal effect.");
  }
  get("story").innerHTML = story;
}

function update() {
  const [left, right] = get("pair").value.split(" ");
  report = compare(sample, left, right);
  explain(sample.metrics, left, right);
  const {rows, total, energy} = report;
  const rules = {
    scenario: "Scenario plans for 14 possible price paths.",
    mean: "Mean uses their hourly average.",
    fixed: "Fixed keeps 4\u00a0MWh overnight between production days.",
    shuffled: "Shuffled redistributes the same 14 prices within each hour across paths."
  };
  if (left === "mean") rules.mean = "Mean uses the hourly average of 14 price paths.";
  put("policyNote", rules[left] + " " + rules[right]);
  put("amountLabel", "Total · " + whole(energy) + " MWh each");
  put("chartNote", "Each bar covers a period of equal water use. Above zero, " + label(left) +
    " earns more. Below zero, " + label(right) + " earns more.");
  put("amount", diff(total));
  get("amount").style.color = tone(total);
  const wins = rows.filter(r => r.difference_ticks > 0).length;
  const losses = rows.filter(r => r.difference_ticks < 0).length;
  put("balance", label(left) + " earned more in " + wins + " periods and less in " + losses +
    ". The schedules tied in " + (rows.length - wins - losses) +
    ". The total for the other periods keeps the original schedules unchanged.");
  put("start", date(rows[0].start));
  put("end", date(rows.at(-1).end));
  get("slider").max = rows.length;
  get("first").hidden = right !== "shuffled";
  get("best").disabled = rows[report.best].difference_ticks <= 0;
  get("worst").disabled = rows[report.worst].difference_ticks >= 0;
  draw();
  selectPeriod(right === "shuffled" ? 0 : report.worst);
}

function study() {
  const key = get("season").value, paired = key === "dependence";
  sample = evidence[key];
  get("mix").disabled = get("mix").hidden = !paired;
  get("pair").value = paired ? "scenario shuffled" : "scenario fixed";
  update();
}

get("season").onchange = study;
get("pair").onchange = update;
get("first").onclick = () => selectPeriod(0);
get("slider").oninput = e => selectPeriod(Number(e.target.value) - 1);
get("best").onclick = () => selectPeriod(report.best);
get("worst").onclick = () => selectPeriod(report.worst);
get("prev").onclick = () => selectPeriod(position - 1);
get("next").onclick = () => selectPeriod(position + 1);
const frame = get("study");
// The sandboxed example reports only its height, including any expanded notes.
window.addEventListener("message", event => {
  if (event.source !== frame.contentWindow) return;
  const height = event.data?.chartHeight;
  if (Number.isInteger(height) && height > 100 && height < 8000) frame.style.height = height + "px";
});
frame.srcdoc = JSON.parse(get("example").textContent);
study();
