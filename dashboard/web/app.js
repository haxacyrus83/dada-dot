"use strict";
const byId = id => document.getElementById(id);
let snapshots = [];
let step = 0;
const el = (tag, text, cls) => {
  const node = document.createElement(tag);
  node.textContent = text;
  if (cls) node.className = cls;
  return node;
};
const clear = node => { node.replaceChildren(); };
const validInt = x => Number.isInteger(x) && x >= 0;
const symbols = ["EURUSD", "XAUUSD", "BTCUSD", "US30", "US500", "NAS100", "BRENT", "WTI", "DXY"];
const roleNames = ["DaDa", "PAMS", "MSL", "VRM", "IMA"];
function validate(data) {
  if (data.mode !== "SYNTHETIC_OFFLINE" || data.order_access !== false || !Array.isArray(data.snapshots) || !data.snapshots.length) throw Error("Invalid demo fixture");
  for (const [i, sample] of data.snapshots.entries()) {
    if (sample.step !== i+1 || !Array.isArray(sample.markets) || !Array.isArray(sample.roles) ||
        sample.markets.length !== symbols.length || sample.roles.length !== roleNames.length) throw Error("Invalid sample shape");
    sample.markets.forEach((v,j) => {
      if (v.symbol !== symbols[j] || !Number.isFinite(v.index) || v.index < 0 ||
          !Number.isFinite(v.change) || !["REFERENCE","EXCLUDED"].includes(v.status)) throw Error("Invalid demo instrument");
    });
    sample.roles.forEach((v,j) => {
      if (v.role !== roleNames[j] || ![v.wait,v.hypotheses,v.resolved,v.uncertain].every(validInt) ||
          v.resolved + v.uncertain > v.hypotheses) throw Error("Invalid role summary");
    });
  }
  return data.snapshots;
}
function render() {
  const sample = snapshots[step];
  if (!sample) return;
  byId("step-label").textContent = "Sample " + sample.step + " / " + snapshots.length;
  byId("status").textContent = "Bundled offline fixture loaded · manual playback only";
  byId("prev").disabled = step === 0;
  byId("next").disabled = step === snapshots.length-1;
  byId("reset").disabled = step === 0;
  const summary = byId("summary");
  clear(summary);
  const items = [["Demo series", String(sample.markets.length)], ["Specialist roles", String(sample.roles.length)], ["Data source", "Synthetic"], ["Order access", "Disabled"]];
  for (const [name,val] of items) {
    const card = el("article","");
    card.append(el("h3",name),el("p",val)); summary.append(card);
  }
  const markets = byId("markets");
  clear(markets);
  for (const v of sample.markets) {
    const card = el("article","");
    card.append(el("h3", v.symbol),el("p",v.index.toFixed(2),"value"),
      el("small", (v.change > 0 ? "+" : "") + v.change.toFixed(2) + " fixture units · not price"),
      el("span",v.status,"state"));
    markets.append(card);
  }
  const roles = byId("roles");
  clear(roles);
  for (const v of sample.roles) {
    const tr = el("tr","");
    tr.append(el("td",v.role),el("td",String(v.wait)),el("td",String(v.hypotheses)),el("td",String(v.resolved)),el("td",String(v.uncertain)));
    roles.append(tr);
  }
}
byId("prev").addEventListener("click", () => { if(step>0) {step--; render();} });
byId("next").addEventListener("click", () => { if(step<snapshots.length-1) {step++; render();} });
byId("reset").addEventListener("click", () => {step=0; render();});
fetch("./fixture.json", {credentials:"omit", cache:"no-store"})
  .then(response => {if(!response.ok) throw Error("Fixture missing"); return response.json();})
  .then(data => { snapshots=validate(data); render(); })
  .catch(() => {byId("status").textContent="Synthetic sample could not be loaded. No market data is shown.";});
