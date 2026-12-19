"use strict";

// Offline example and arithmetic. Run with node tests/test_pairing_browser.cjs.
const assert = require("node:assert/strict");
const {readFileSync} = require("node:fs");
const {join} = require("node:path");
const {solve} = require("../hydropower/dependence/pairing.js");

const text = path => readFileSync(join(__dirname, "..", path), "utf8").replaceAll("\r\n", "\n");
const page = text("results/dependence/example.html");
const expectedPage = text("hydropower/dependence/example.html")
  .replace("<!--pairing.js-->", () => text("hydropower/dependence/pairing.js"))
  .replace("<!--view.js-->", () => text("hydropower/dependence/view.js"));
assert.equal(page, expectedPage, "stale interactive example");

// A linear payoff attains its maximum at a vertex. Include half-MWh splits
// as well to check partial sales at indifference. List earlier sales first
// to resolve ties in the fixed plan by selling today.
const schedules = [];
for (let now = 2; now >= 0; --now) {
  for (let first = 2 - now; first >= 0; --first) {
    schedules.push([now, first, 2 - now - first]);
  }
}

function enumerate(price, together) {
  const states = [[100, 100], [100, 0], [0, 100], [0, 0]];
  const weights = [together, 50 - together, 50 - together, together];
  // Cash is in half-øre after weighting by percentage points. Each row
  // represents a feasible allocation, each column a possible pair of prices.
  const table = schedules.map(([now, first, second]) => states.map(([a, b], j) =>
    weights[j] * (price * now + a * first + b * second)));
  const sum = values => values.reduce((a, b) => a + b, 0);
  const fixed = table.map(sum);
  const meanChoice = schedules[fixed.indexOf(Math.max(...fixed))][0];
  function adaptive(options) {
    const cash = sum(states.map((_, j) => Math.max(...options.map(row => row[j]))));
    assert.equal(cash % 2, 0);
    return cash / 2;
  }
  // Choose today's quantity before seeing the state. Only the remaining
  // water can be reallocated separately in each state.
  const values = [0, 1, 2].map(now =>
    adaptive(table.filter((_, i) => schedules[i][0] === now)));
  const optimal = Math.max(...values);
  assert.equal(2 * values[1], values[0] + values[2]);
  const decision = values[1] === optimal ? "tie" : values[0] === optimal ? "wait" : "sell";
  return {
    weights, wait: values[0], optimal, decision, perfect: adaptive(table),
    meanPlan: values[meanChoice],
  };
}

for (let together = 0; together <= 50; ++together) {
  for (let price = 0; price <= 120; ++price) {
    assert.deepEqual(solve(price, together), enumerate(price, together),
      `price=${price}, together=${together}`);
  }
}

for (const bad of [-1, 1.5, NaN, Infinity, null, undefined, "10", true]) {
  assert.throws(() => solve(bad, 25));
  assert.throws(() => solve(50, bad));
}
assert.throws(() => solve(121, 25));
assert.throws(() => solve(50, 51));
console.log("Pairing math verified for all 6,171 combinations of prices and joint probabilities.");
