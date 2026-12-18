"use strict";

const get = id => document.getElementById(id);
const put = (id, value) => { get(id).textContent = value; };
const money = ore => (ore / 100).toFixed(ore % 100 ? 2 : 0) + " NOK";
const patterns = document.querySelectorAll("[data-q]");
const labels = ["100 → 100", "100 → 0", "0 → 100", "0 → 0"];

function update() {
  const price = Number(get("price").value);
  const together = Number(get("pairing").value);
  const s = solve(price, together);
  const sell = price * 100;
  put("q", together + "%");
  put("offer", price + " NOK/MWh");
  for (const button of patterns) {
    button.setAttribute("aria-pressed", String(Number(button.dataset.q) === together));
  }
  get("paths").innerHTML = s.weights.map((weight, i) =>
    '<div class="path' + (weight ? '' : ' off') + '"><div class="row">' +
    '<span>' + labels[i] + '</span><span class="weight">' + weight + '%</span></div>' +
    '<small>Waiting pays ' + (i === 3 ? '0' : '100') + ' NOK</small>' +
    '<div class="track"><i style="width:' + weight + '%"></i></div></div>').join("");
  put("reason", "There is a " + (100 - together) + "% chance of at least one high price and a " +
    together + "% chance both hours pay zero.");
  put("action", {sell:"Sell now", wait:"Save the water", tie:"Either choice works"}[s.decision]);
  put("advantage", s.decision === "tie" ? "Any split earns " + money(s.optimal) + " in expectation." :
    "Expected advantage of " + money(Math.abs(s.wait - sell)) + " for this 1 MWh.");
  put("sell", money(sell));
  put("future", money(s.wait));
  get("now").style.width = (sell / 120) + "%";
  get("later").style.width = (s.wait / 120) + "%";
  put("formula", "Waiting pays 100 NOK with probability " + (100 - together) +
    "% and zero otherwise. The expected sale is " + money(s.wait) + ".");
  put("mean", money(s.meanPlan));
  put("perfect", money(s.perfect));
}
for (const button of patterns) {
  button.onclick = () => { get("pairing").value = button.dataset.q; update(); };
}
get("price").oninput = get("pairing").oninput = update;
get("reset").onclick = () => {
  get("price").value = 60;
  get("pairing").value = 50;
  update();
};
update();
