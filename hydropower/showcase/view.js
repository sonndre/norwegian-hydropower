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
const span = p => p.days === 1 ? date(p.start) :
  date(p.start, p.start.slice(0,4) !== p.end.slice(0,4)) + " – " + date(p.end);
let report, sample, bars, position;

function draw() {
  const plot = get("plot");
  plot.replaceChildren();
  const {rows, best, worst} = report;
  const max = Math.max(rows[best].difference_ticks, -rows[worst].difference_ticks);
  const step = max > 50000000 ? 50000000 : 10000000;
  const limit = x => Math.max(1, Math.ceil(x / step)) * step;
  const high = limit(rows[best].difference_ticks), low = limit(-rows[worst].difference_ticks);
  const y = x => 100 * (high - x) / (high + low);
  for (const tick of [high, 0, -low]) {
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
    bar.style.background = tone(x);
    bar.style.height = "max(2px," + Math.abs(y(x) - y(0)) + "%)";
    if (x > 0) bar.style.bottom = (100 - y(0)) + "%";
    else bar.style.top = x < 0 ? y(0) + "%" : "calc(" + y(0) + "% - 1px)";
    b.append(bar);
    b.onclick = () => selectPeriod(i);
    plot.append(b);
    return b;
  });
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
  put("volume", "Each sold " + whole(p.mwh_each) + " MWh. Both opened with " +
    p.opening + " MWh and closed with " + p.closing + " MWh.");
  const policies = [p.left, p.right];
  get("sales").innerHTML = policies.map((name, k) =>
    "<div class='sale'>" + label(name) + "<b>" + cash(k ? p.rightCash : p.leftCash) +
    " NOK</b></div>").join("");
  put("concentration", "Without this period the remaining sales difference is " +
    diff(report.total - p.difference_ticks) + ". This is a sensitivity check after the fact. No schedules were rerun.");
  get("head").innerHTML = "<tr><th>Day</th>" + policies.map(name =>
    "<th>" + label(name) + " · NOK</th>").join("") + "</tr>";
  const [a, b] = policies.map(name => sample.daily.filter(d =>
    d.policy === name && d.day >= p.start && d.day <= p.end));
  get("days").innerHTML = a.map((d, j) => "<tr><td>" + date(d.day, false) + "</td>" +
    [d, b[j]].map(r => "<td>" + cash(r.cash_ticks) + "<small>" + r.mwh +
      " MWh</small></td>").join("") + "</tr>").join("");
}

function explain(m, paired) {
  const score = m.crps_x2744 / (2744 * 10000 * m.hours);
  if (paired) {
    const denominator = BigInt(m.hours / 24 * 276) * 1960000n ** 2n;
    const decimal = value => Number((BigInt(value) * 100n + denominator / 2n) / denominator) / 100;
    put("story", "Keeping each day’s prices together earned " + cash(m.scenario_ticks - m.shuffled_ticks) +
      " NOK more than shuffling them between paths. The hourly forecasts were identical. " +
      "Fixed still earned " + cash(m.fixed_ticks - m.scenario_ticks) + " NOK more than Scenario.");
    put("scores", "Both scored " + number(score) + " NOK/MWh on hourly CRPS. The variogram score compares " +
      "absolute price spreads across all pairs of hours with the next forecast. Scenario scored " +
      number(decimal(m.scenario_vs)) + " and Shuffled " + number(decimal(m.shuffled_vs)) +
      " (NOK/MWh)². Lower is better.");
    put("limits", "With the same opening water the policies disagreed " + m.changed +
      " times. The next forecast favored Scenario " + m.supported +
      " times. Only one shuffle was tested, chosen before retrieving prices.");
    return;
  }
  const point = m.point_ticks / (10000 * m.hours);
  const pct = (100 * (1 - score / point)).toFixed(1);
  put("story", "Scenario beat Mean by " + pct + "% on the score for the next forecast update. " +
    "Over " + m.days + " days, it earned " + cash(m.mean_ticks - m.scenario_ticks) +
    " NOK less than Mean and " + cash(m.fixed_ticks - m.scenario_ticks) +
    " NOK less than Fixed in simulated sales.");
  put("scores", "Across " + whole(m.hours) + " hours, Scenario scored " + number(score) +
    " NOK/MWh and Mean scored " + number(point) + ". From identical opening stock, the plans chose different targets " +
    m.changed + " times. The next forecast supported Scenario’s choice " + m.supported + " times.");
  put("limits", get("season").value === "winter" ?
    "The winter protocol and opening schedules were saved before retrieving delivery prices. The primary comparison is Scenario against Fixed." :
    "Summer is an exploratory reference. The historical windows differ in length and dates, so they cannot isolate a seasonal effect.");
}

function update() {
  const [left, right] = get("pair").value.split(" ");
  report = compare(sample, left, right);
  const {rows, total, energy} = report;
  put("amountLabel", label(left) + " − " + label(right) + " · " + whole(energy) + " MWh each");
  put("amount", diff(total));
  get("amount").style.color = tone(total);
  const wins = rows.filter(r => r.difference_ticks > 0).length;
  const losses = rows.filter(r => r.difference_ticks < 0).length;
  put("balance", wins + " ahead · " + losses + " behind · " + (rows.length - wins - losses) + " tied");
  put("start", date(rows[0].start));
  put("end", date(rows.at(-1).end));
  put("count", rows.length + " periods · NOK");
  get("slider").max = rows.length;
  get("first").hidden = right !== "shuffled";
  draw();
  selectPeriod(right === "shuffled" ? 0 : report.worst);
}

function study() {
  const key = get("season").value, paired = key === "dependence";
  sample = evidence[key];
  get("mix").disabled = get("mix").hidden = get("shuffle").hidden = !paired;
  get("pair").value = paired ? "scenario shuffled" : "scenario fixed";
  explain(sample.metrics, paired);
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
bindTabs(document.querySelectorAll('[role="tab"]'), tab => get(tab.getAttribute("aria-controls")));
const frame = get("study");
frame.srcdoc = JSON.parse(get("example").textContent);
function fit() {
  frame.style.height = (window.innerHeight - document.querySelector("header").offsetHeight) + "px";
}
window.addEventListener("resize", fit);
fit();
study();
