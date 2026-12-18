"use strict";

// Preserve the exact order of objectives even when price differences are tiny.
function evaluate(day, b) {
  if (!Number.isInteger(b) || b < 0 || b > 32) throw new RangeError("Invalid stock");
  const objectives = day.today.map((p, i) => 196 * p + day.future[i]);
  const deterministic = day.today.map((p, i) => p + day.mean[i]);
  if (![...objectives, ...deterministic].every(Number.isSafeInteger)) {
    throw new Error("Expected exact objective values");
  }
  const target = objectives.indexOf(Math.max(...objectives));
  const mean = deterministic.indexOf(Math.max(...deterministic));
  const changes = (v, k) => v.slice(1).map((p, i) => (p - v[i]) / k);
  return {
    target, mean,
    cost: changes(day.today, -10000),
    value: changes(day.future, 1960000),
    loss: (objectives[target] - objectives[b]) / 1960000,
    energy: 96 + day.open - b,
  };
}

if (typeof module !== "undefined") module.exports = {evaluate};
