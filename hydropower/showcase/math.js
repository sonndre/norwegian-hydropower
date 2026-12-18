"use strict";

// A tick is 0.0001 NOK. Sum integers before formatting in the view.
function compare(sample, left, right) {
  const path = name => sample.daily.filter(d => d.policy === name);
  const a = path(left), b = path(right);
  const periods = sample.periods.filter(p => p.left === left && p.right === right);
  let total = 0, energy = 0, best = 0, worst = 0, offset = 0;
  const rows = periods.map((p, i) => {
    const opening = a[offset].opening_mwh;
    let leftCash = 0, rightCash = 0, leftMwh = 0, rightMwh = 0;
    if (opening !== b[offset].opening_mwh || a[offset].day !== p.start) {
      throw Error("Period must start with equal water");
    }
    for (let t = 0; t < p.days; t++, offset++) {
      const x = a[offset], y = b[offset];
      if (x.day !== y.day || (x.closing_mwh === y.closing_mwh) !== (t + 1 === p.days)) {
        throw Error("Period must end at the first return to equal water");
      }
      leftCash += x.cash_ticks;
      rightCash += y.cash_ticks;
      leftMwh += x.mwh;
      rightMwh += y.mwh;
    }
    const last = a[offset - 1];
    if (last.day !== p.end || leftMwh !== rightMwh || leftMwh !== p.mwh_each ||
        leftCash - rightCash !== p.difference_ticks) throw Error("Period mismatch");
    total += p.difference_ticks;
    energy += p.mwh_each;
    if (p.difference_ticks > periods[best].difference_ticks) best = i;
    if (p.difference_ticks < periods[worst].difference_ticks) worst = i;
    return {...p, opening, closing: last.closing_mwh, leftCash, rightCash};
  });
  const m = sample.metrics;
  if (!rows.length || offset !== a.length || offset !== b.length || energy !== m.mwh ||
      total !== m[left + "_ticks"] - m[right + "_ticks"]) throw Error("Incomplete comparison");
  return {rows, total, energy, best, worst};
}

if (typeof module !== "undefined") module.exports = {compare};
