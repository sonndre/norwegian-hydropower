"use strict";

// Offline arithmetic and keyboard logic. Run with node tests/test_showcase_browser.cjs.
const assert = require("node:assert/strict");
const {readFileSync} = require("node:fs");
const {join} = require("node:path");
const {compare} = require("../hydropower/showcase/math.js");
const {bindTabs} = require("../hydropower/showcase/tabs.js");

const text = name => readFileSync(join(__dirname, "..", name), "utf8").replaceAll("\r\n", "\n");
const sum = (rows, key) => rows.reduce((total, row) => total + Number(row[key]), 0);
const page = text("docs/index.html");
assert.ok(page.includes(text("hydropower/showcase/math.js").trim()), "stale embedded math");
assert.ok(page.includes(text("hydropower/showcase/tabs.js").trim()), "stale tab handlers");
const block = page.match(/<script id="evidence" type="application\/json">([\s\S]*?)<\/script>/);
assert.ok(block, "missing showcase evidence");
const evidence = JSON.parse(block[1]);
const metrics = JSON.parse(text("results/winter/diagnostics.json"));
const pairs = [["scenario", "fixed"], ["scenario", "mean"], ["mean", "fixed"]];

// The bundled CSVs contain only unquoted identifiers, ISO dates and numbers.
function ledger(folder, name) {
  const [header, ...lines] = text(`results/${folder}/${name}.csv`).trimEnd().split("\n");
  const keys = header.split(",");
  return lines.map(line => {
    const cells = line.split(",");
    assert.equal(cells.length, keys.length);
    return Object.fromEntries(keys.map((key, i) => [key, cells[i]]));
  });
}

// Forecast scores concern the next issue. The final delivery has no such update.
const updates = ledger("winter", "updates");
function checkUpdates(window, dates, info) {
  assert.deepEqual(info, metrics[window]);
  const rows = updates.filter(r => r.window === window);
  assert.deepEqual(rows.map(r => r.day), dates.slice(0, -1));
  assert.equal(info.days, dates.length);
  assert.equal(info.hours, 24 * rows.length);
  assert.equal(info.levels, sum(rows, "level_hit"));
  for (const key of ["hourly_hits", "shape_hits", "crps_x2744", "point_ticks"]) {
    assert.ok(Number.isSafeInteger(info[key]));
    assert.equal(info[key], sum(rows, key));
  }
  const signs = rows.filter(r => +r.scenario_target_mwh !== +r.mean_target_mwh)
    .map(r => Math.sign(+r.updated_delta_ticks));
  assert.equal(info.changed, signs.length);
  for (const [key, sign] of [["opposed", -1], ["tied", 0], ["supported", 1]]) {
    assert.equal(info[key], signs.filter(s => s === sign).length);
  }
}

function checkDependence(dates, info) {
  const rows = ledger("dependence", "scores");
  assert.deepEqual(rows.map(r => r.day), dates.slice(0, -1));
  // Keep both variogram numerators out of floating point, including during
  // JSON parsing. Individual days already exceed Number.MAX_SAFE_INTEGER.
  const raw = text("results/dependence/metrics.json");
  const run = JSON.parse(raw.replace(/("(?:scenario|shuffled)_vs"\s*:\s*)(\d+)/g, '$1"$2"'));
  for (const key of ["scenario_vs", "shuffled_vs"]) {
    const total = rows.reduce((value, r) => value + BigInt(r[key]), 0n);
    assert.equal(run[key], total.toString());
    assert.equal(info[key], total.toString());
  }
  const changed = rows.filter(r => +r.scenario_target_mwh !== +r.shuffled_target_mwh);
  const supported = changed.filter(r => +r.updated_delta_ticks > 0).length;
  const opposed = changed.filter(r => +r.updated_delta_ticks < 0).length;
  assert.deepEqual([changed.length, supported, opposed], [60, 43, 17]);
  assert.equal(run.updates, rows.length);
  assert.equal(run.crps_x2744, sum(rows, "crps_x2744"));
  assert.equal(run.different_targets, changed.length);
  assert.equal(run.supported, supported);
  assert.equal(run.opposed, opposed);
  assert.deepEqual(info, {
    days: dates.length, hours: 24 * rows.length, mwh: run.energy_each_mwh,
    scenario_ticks: run.gross_ticks.scenario, shuffled_ticks: run.gross_ticks.shuffled,
    mean_ticks: run.gross_ticks.mean, fixed_ticks: run.gross_ticks.fixed,
    perfect_ticks: run.gross_ticks.perfect, changed: changed.length, supported, opposed,
    crps_x2744: run.crps_x2744, scenario_vs: run.scenario_vs, shuffled_vs: run.shuffled_vs,
  });
}

function checkMetrics(window, folder, dates, info) {
  if (window === "dependence") checkDependence(dates, info);
  else checkUpdates(window, dates, info);
  assert.equal(info.mwh, 96 * dates.length);
  const totals = ledger(folder, "totals");
  assert.deepEqual(totals.map(r => r.policy).sort(), ["fixed", "mean", "perfect", "scenario"]);
  for (const row of totals) {
    assert.equal(info[row.policy + "_ticks"], +row.cash_ticks);
    assert.equal(info.mwh, +row.mwh);
  }
}

// Construct the boundaries directly from daily inventory. Each comparison
// starts with equal water and ends at the first return to equal water.
function checkPair(sample, paths, left, right) {
  const a = paths[left], b = paths[right];
  const report = compare(sample, left, right);
  const boundaries = a.flatMap((r, i) => r.closing_mwh === b[i].closing_mwh ? [i + 1] : []);
  const ledgerRows = sample.periods.filter(r => r.left === left && r.right === right);
  assert.equal(boundaries.at(-1), a.length);
  assert.equal(report.rows.length, boundaries.length);
  assert.equal(ledgerRows.length, boundaries.length);
  const differences = [];
  let start = 0;
  for (const [j, end] of boundaries.entries()) {
    const x = a.slice(start, end), y = b.slice(start, end);
    const opening = x[0].opening_mwh, closing = x.at(-1).closing_mwh;
    assert.equal(opening, y[0].opening_mwh);
    const energy = 96 * (end - start) + opening - closing;
    assert.equal(sum(x, "mwh"), energy);
    assert.equal(sum(y, "mwh"), energy);
    const leftCash = sum(x, "cash_ticks"), rightCash = sum(y, "cash_ticks");
    const period = {
      left, right, start: x[0].day, end: x.at(-1).day, days: end - start,
      mwh_each: energy, difference_ticks: leftCash - rightCash,
    };
    assert.deepEqual(ledgerRows[j], period);
    const expected = {...period, opening, closing, leftCash, rightCash};
    for (const [key, value] of Object.entries(expected)) {
      assert.equal(report.rows[j][key], value, `${left} vs ${right}, ${period.start}: ${key}`);
    }
    differences.push(leftCash - rightCash);
    start = end;
  }
  assert.equal(report.total, sum(a, "cash_ticks") - sum(b, "cash_ticks"));
  assert.equal(report.total, sum(ledgerRows, "difference_ticks"));
  assert.equal(report.energy, sample.metrics.mwh);
  assert.equal(report.energy, sum(ledgerRows, "mwh_each"));
  assert.equal(report.best, differences.indexOf(Math.max(...differences)));
  assert.equal(report.worst, differences.indexOf(Math.min(...differences)));
  return boundaries.length;
}

let matched = 0, comparisons = 0;
for (const [window, folder, first, count] of [
  ["summer", "water", "2024-05-01", 112], ["winter", "winter", "2024-12-16", 98],
  ["dependence", "dependence", "2025-05-19", 133],
]) {
  const sample = evidence[window];
  const dates = Array.from({length: count}, (_, i) =>
    new Date(Date.parse(first) + 86400000 * i).toISOString().slice(0, 10));
  checkMetrics(window, folder, dates, sample.metrics);
  const plans = ledger(folder, "daily"), intervals = ledger(folder, "periods");
  const policies = ["fixed", "mean", "scenario"];
  const pairings = [...pairs];
  if (window === "dependence") {
    plans.push(...ledger(folder, "shuffled"));
    intervals.push(...ledger(folder, "matched"));
    policies.push("shuffled");
    pairings.push(["scenario", "shuffled"]);
  }
  const daily = plans.map(r => ({
    day: r.day, policy: r.policy, opening_mwh: +r.opening_mwh, closing_mwh: +r.closing_mwh,
    mwh: +r.mwh, cash_ticks: +r.cash_ticks,
  }));
  const periods = intervals.map(r => ({
    ...r, days: +r.days, mwh_each: +r.mwh_each, difference_ticks: +r.difference_ticks,
  }));
  assert.equal(daily.length, count * policies.length);
  assert.deepEqual(sample.daily, daily);
  assert.deepEqual(sample.periods, periods);
  const paths = {};
  for (const policy of policies) {
    const rows = daily.filter(r => r.policy === policy);
    assert.deepEqual(rows.map(r => r.day), dates);
    let stock = 16;
    for (const r of rows) {
      assert.equal(r.opening_mwh, stock);
      stock += 96 - r.mwh;
      assert.ok(stock >= 0 && stock <= 32);
      assert.equal(r.closing_mwh, stock);
    }
    assert.equal(stock, 16);
    assert.equal(sum(rows, "mwh"), sample.metrics.mwh);
    assert.equal(sum(rows, "cash_ticks"), sample.metrics[policy + "_ticks"]);
    paths[policy] = rows;
  }
  const verified = pairings.reduce((n, [l, r]) => n + checkPair(sample, paths, l, r), 0);
  assert.equal(verified, periods.length);
  matched += verified;
  comparisons += pairings.length;
}

// With zero prices every matched period ties, regardless of its duration.
const tied = {
  daily: evidence.winter.daily.map(r => ({...r, cash_ticks: 0})),
  periods: evidence.winter.periods.map(r => ({...r, difference_ticks: 0})),
  metrics: {...metrics.winter, fixed_ticks: 0, mean_ticks: 0, scenario_ticks: 0, perfect_ticks: 0},
};
const flat = compare(tied, "scenario", "fixed");
assert.deepEqual([flat.best, flat.worst, flat.total], [0, 0, 0]);
assert.deepEqual([comparisons, matched], [10, 483]);
console.log(`Showcase math verified for all ${comparisons} comparisons and ${matched} matched periods.`);

// The buttons own keyboard focus. A browser handles Enter, Space and Tab natively.
let focus;
const tabs = [0, 1].map(index => ({
  panel: {},
  focus() { focus = index; },
  setAttribute(key, value) { this[key] = value; },
}));
bindTabs(tabs, tab => tab.panel);
function selected(index) {
  assert.equal(focus, index);
  tabs.forEach((tab, i) => {
    assert.equal(tab.tabIndex, i === index ? 0 : -1);
    assert.equal(tab["aria-selected"], String(i === index));
    assert.equal(tab.panel.hidden, i !== index);
  });
}
function press(key, expected, handled = true, modifiers = {}) {
  let prevented = false;
  tabs[focus].onkeydown({key, ...modifiers, preventDefault() { prevented = true; }});
  assert.equal(prevented, handled);
  selected(expected);
}
tabs[0].onclick();
selected(0);
press("ArrowLeft", 1);
press("ArrowRight", 0);
press("End", 1);
press("Home", 0);
tabs[1].onclick();
selected(1);
press("Tab", 1, false);
press("ArrowDown", 1, false);
press("ArrowLeft", 1, false, {altKey: true});
console.log("Showcase tab focus, visibility, wraparound and native key handling verified.");
