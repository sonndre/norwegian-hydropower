"use strict";

const el = id => document.getElementById(id);
const {days, periods, totals} = JSON.parse(el("evidence").textContent);
const pretty = (n, signed = false) => n.toLocaleString("en-GB", {
  minimumFractionDigits: 2, maximumFractionDigits: 2, signDisplay: signed ? "exceptZero" : "auto",
}).replace("-", "−");
const dateName = date => new Date(date + "T12:00Z").toLocaleDateString("en-GB",
  {day: "numeric", month: "short", timeZone: "UTC"});
const money = ticks => pretty(ticks / 10000, true) + " NOK";
let index = 0;

function draw(r, b) {
  const w = Math.max(el("plot").clientWidth, 240), h = el("plot").clientHeight;
  const lo = Math.min(...r.cost, ...r.value), hi = Math.max(...r.cost, ...r.value);
  const spacing = Math.max(1, Math.ceil((hi - lo) / 4));
  const min = Math.floor(lo / spacing) * spacing;
  const max = Math.max(min + spacing, Math.ceil(hi / spacing) * spacing);
  const x = i => 44 + (w - 58) * i / 32;
  const y = v => 16 + (h - 49) * (max - v) / (max - min);
  const line = (a,c,d,e,color) => '<path d="M'+a+' '+c+'L'+d+' '+e+'" stroke="'+color+'"/>';
  const text = (a,c,label,anchor) => '<text x="'+a+'" y="'+c+'" text-anchor="'+anchor+'" fill="#506875" font-size="12">'+label+'</text>';
  let content = "";
  for (let i = min; i <= max; i += spacing) {
    content += line(x(0),y(i),x(32),y(i),"#dce5e7") + text(x(0)-7,y(i)+4,i,"end");
  }
  for (let i = 0; i <= 32; i += w < 400 ? 8 : 4) {
    content += text(x(i),h-10,i,"middle");
  }
  function stairs(values, color, dash) {
    let path = "M"+x(0)+" "+y(values[0]);
    values.forEach((v,j) => {path += "V"+y(v)+"H"+x(j+1);});
    return '<path d="'+path+'" fill="none" stroke="'+color+'" stroke-width="2.7" stroke-dasharray="'+dash+'"/>';
  }
  const unit = Math.min(b,31);
  content += '<rect x="'+x(unit)+'" y="9" width="'+(x(1)-x(0))+'" height="'+(h-35)+'" fill="#16415d" opacity=".08"/>';
  content += stairs(r.value,"#00786b","none") + stairs(r.cost,"#b34b24","7 4");
  content += line(x(b),6,x(b),h-26,"#123344");
  el("plot").innerHTML = '<svg role="img" aria-label="Cost today and expected value tomorrow for each additional MWh of stored water" viewBox="0 0 '+w+' '+h+'">'+content+'</svg>';
}

function render() {
  const day = days[index], b = Number(el("stock").value), r = evaluate(day,b);
  const j = Math.min(b,31);
  draw(r,b);
  el("level").textContent = b + " MWh";
  el("held").textContent = b;
  const waterY = 120 - b * 3.35;
  el("water").setAttribute("y",waterY);
  el("wave").setAttribute("d","M0 "+waterY+" H400");
  el("opening").textContent = day.open + " MWh";
  el("generation").textContent = r.energy + " MWh";
  el("cost").textContent = (r.loss > 0 && r.loss < 0.005 ? "<0.01" : pretty(r.loss)) + " NOK";
  const now = r.cost[j] < 0 ? "adds " : "costs ";
  const later = r.value[j] < 0 ? "cuts expected sales by " : "adds an expected ";
  el("reason").textContent = (b===32 ? "At capacity. " : "") + "From " + j + " to " + (j+1) +
    " MWh, saving water " + now + pretty(Math.abs(r.cost[j])) + " NOK today and " + later +
    pretty(Math.abs(r.value[j])) + " NOK tomorrow. Net change " +
    pretty(r.value[j] - r.cost[j],true) + " NOK.";
  for (const [id, label, target] of [["mean","Mean",r.mean],["best","Scenario",r.target]]) {
    el(id).textContent = label + " · " + target + " MWh";
    el(id).setAttribute("aria-pressed",String(b===target));
  }
}

function setStock(b) {
  el("stock").value = b;
  render();
}

function select(i) {
  index = i;
  el("date").selectedIndex = i;
  el("prev").disabled = i===0;
  el("next").disabled = i===days.length-1;
  const d = days[i], r = evaluate(d,0);
  el("mean").onclick = () => setStock(r.mean);
  el("best").onclick = () => setStock(r.target);
  const p = periods.find(q => q.start <= d.date && d.date <= q.end);
  const dates = dateName(p.start) + (p.start === p.end ? "" : " – " + dateName(p.end));
  el("period").textContent = dates + " · Scenario minus Mean came to " +
    money(p.difference_ticks) + " on " + p.mwh_each + " MWh each.";
  setStock(r.target);
}

const gaps = days.map(day => {
  const r = evaluate(day,0);
  return Math.abs(r.target - r.mean);
});
const worst = periods.reduce((a,b) => a.difference_ticks <= b.difference_ticks ? a : b);
days.forEach(d => el("date").add(new Option(dateName(d.date) + " 2024",d.date)));
el("date").onchange = () => select(el("date").selectedIndex);
el("prev").onclick = () => select(index-1);
el("next").onclick = () => select(index+1);
el("gap").onclick = () => select(gaps.indexOf(Math.max(...gaps)));
el("bad").onclick = () => select(days.findIndex(d => d.date === worst.start));
el("stock").oninput = render;
el("vsMean").textContent = money(totals.scenario-totals.mean);
el("vsFixed").textContent = money(totals.scenario-totals.fixed);
window.addEventListener("resize",render);
el("gap").click();
