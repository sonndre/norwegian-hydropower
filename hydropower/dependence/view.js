"use strict";

const get = id => document.getElementById(id);
const put = (id, value) => { get(id).textContent = value; };
const money = ore => (ore / 100).toFixed(ore % 100 ? 2 : 0) + " NOK";
const patterns = document.querySelectorAll("[data-q]");
const labels = ["100 → 100", "100 → 0", "0 → 100", "0 → 0"];

// Each side has fixed 50% marginals. Allocate the inner edges to crossing paths.
function draw(weights) {
  const h = weights[0] * 1.44, c = weights[1] * 1.44;
  const top = 51, bottom = 246;
  const ribbons = [
    [top,top,h], [top+h,bottom-h-c,c],
    [bottom-h-c,top+h,c], [bottom-h,bottom-h,h]
  ];
  let art = "";
  ribbons.forEach(([a,b,width],i) => {
    if (width === 0) return;
    const color = i === 3 ? "#a74924" : i === 0 ? "#19558c" : "#2b709f";
    const d = "M54 " + a + " H143 C263 " + a + " 297 " + b + " 417 " + b +
      " H506 v" + width + " H417 C297 " + (b+width) + " 263 " + (a+width) + " 143 " + (a+width) + " H54 Z";
    art += '<path fill="' + color + '" stroke="white" stroke-width="1" d="' + d + '"/>';
    if (width >= 25) art += '<text class="pct" x="98" y="' + (a + width/2 + 6) + '">' + weights[i] + '%</text>';
  });
  get("flow").innerHTML = art;
  put("flowdesc", labels.map((l,i) => l + " at " + weights[i] + "%").join(". "));
}

function update() {
  const price = Number(get("price").value);
  const together = Number(get("pairing").value);
  const s = solve(price, together);
  const sell = price * 100;
  put("q", together + "%");
  put("offer", price + " NOK/MWh");
  get("price").setAttribute("aria-valuetext", price + " NOK per megawatt-hour");
  get("pairing").setAttribute("aria-valuetext", together + "%");
  for (const button of patterns) {
    button.setAttribute("aria-pressed", String(Number(button.dataset.q) === together));
  }
  draw(s.weights);
  get("paths").innerHTML = s.weights.map((weight, i) =>
    '<tr><td>' + labels[i] + '</td><td>' + weight + '%</td>' +
    '<td>' + (i === 3 ? '0' : '100') + ' NOK</td></tr>').join("");
  put("action", {sell:"Sell now", wait:"Save the water", tie:"Either choice works"}[s.decision]);
  const difference = money(Math.abs(s.wait - sell));
  const value = together === 0 ? "Waiting guarantees " + money(s.wait) :
    "Waiting is worth " + money(s.wait) + " on average";
  const comparison = s.decision === "wait" ? " more than " : " less than ";
  const result = s.decision === "tie" ? "Any split earns " + money(s.wait) + " in expectation." :
    value + ", " + difference + comparison + "today’s " + money(sell) + ".";
  put("advantage", result.replaceAll(" NOK", "\u00a0NOK"));
  put("formula", "Wait = " + (100 - together) + "% × 100 NOK = " + money(s.wait) + ".");
  put("mean", money(s.meanPlan));
  put("perfect", money(s.perfect));
}
for (const button of patterns) {
  button.onclick = () => { get("pairing").value = button.dataset.q; update(); };
}
get("price").oninput = get("pairing").oninput = update;
get("reset").onclick = () => {
  for (const control of document.querySelectorAll("input")) control.value = control.defaultValue;
  update();
};
if (window === parent) document.body.classList.add("standalone");
else {
  get("intro").hidden = true;
  new ResizeObserver(([entry]) => {
    parent.postMessage({chartHeight:Math.ceil(entry.contentRect.height)}, "*");
  }).observe(document.querySelector("main"));
}
update();
