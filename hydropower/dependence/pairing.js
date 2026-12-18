"use strict";

// Electricity in storage is 1 MWh. All revenue amounts are integer øre.
// The high and low prices are 100 and 0 NOK/MWh in each future hour.
function solve(price, together) {
  if (!Number.isInteger(price) || price < 0 || price > 120 ||
      !Number.isInteger(together) || together < 0 || together > 50) {
    throw new RangeError("Expected an integer price from 0 to 120 and probability from 0 to 50.");
  }
  const weights = [together, 50 - together, 50 - together, together];
  const sell = price * 100;
  const wait = (100 - together) * 100; // Only low-low misses the high price.
  const optimal = Math.max(sell, wait);
  const decision = sell === wait ? "tie" : sell > wait ? "sell" : "wait";
  const perfect = together * price + (100 - together) * Math.max(100, price);
  const meanPlan = price >= 50 ? sell : wait;
  return {weights, wait, optimal, decision, perfect, meanPlan};
}

if (typeof module !== "undefined") module.exports = {solve};
