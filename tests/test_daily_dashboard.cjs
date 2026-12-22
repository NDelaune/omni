"use strict";
// Exercise the actual home-panel code with synthetic workspace/API results.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");
const src = fs.readFileSync(path.join(__dirname, "..", "static", "app.js"), "utf8");
const fn = src.slice(src.indexOf("function dailyActionPanel()"), src.indexOf("function homePage()"));
const make = (type, ...children) => ({
  type, children, isConnected: true, setAttribute() {},
  replaceChildren(...next) { this.children = next; },
});
const flatten = v => typeof v === "object" ? flatten(v.children) : String(v);
function walk(v) {
  if (Array.isArray(v)) return v.map(walk).join(" ");
  if (v && typeof v === "object") return walk(v.children);
  return String(v);
}
async function render(stores, review, reject = false, detached = false) {
  const calls = [];
  let inventory;
  const context = {
    state: { sources: [{warning: "check"}, {}], invitations: [{id: 17}] },
    box(type, ...cs) { const b = make(type, ...cs); if (type === "daily-inventory") inventory = b; return b; },
    node: (tag, value) => make(tag, value),
    btn: (label, action) => make("button", label),
    metric: (label, value) => make("metric", label, value),
    panel: (label, ...cs) => make("panel", label, ...cs),
    navigate() {}, refresh() {}, stockReview() {},
    async api(path, body) {
      calls.push({path, body});
      if (path === "inventory-stores") return {stores};
      if (reject) throw new Error("Network unavailable");
      return review;
    }
  };
  const panel = vm.runInNewContext(fn + "\ndailyActionPanel()", context);
  if (detached) inventory.isConnected = false;
  await new Promise(resolve => setImmediate(resolve));
  return {text:walk(panel), calls};
}
(async () => {
  const sample = {summary:{rows:20,out:4,low:5,overdue:3,flagged:10},cutoff:"2026-12-15"};
  let r = await render([{id:2,name:"Demo"}], sample);
  assert.match(r.text, /Out of stock 4 Low stock 5 Overdue counts 3/);
  assert.match(r.text, /10 distinct store\/item counts need attention/);
  assert.match(r.text, /1 saved file has an import warning/);
  assert.match(r.text, /1 pending sharing invitation/);
  assert.match(r.text, /2026-12-15/);
  assert.equal(r.calls[1].path,"stock-review");
  assert.equal(r.calls[1].body.days,7);
  r = await render([], sample);
  assert.match(r.text, /No stores available/);
  assert.equal(r.calls.length, 1);
  r = await render([{id:2}], sample, true);
  assert.match(r.text, /totals are unavailable/);
  assert.doesNotMatch(r.text, /Out of stock 0/);
  r = await render([{id:2}], sample, false, true);
  assert.doesNotMatch(r.text,/Out of stock 4/);
  assert.equal(r.calls.length,1);
  r = await render([{id:2}],{summary:{rows:0,out:0,low:0,overdue:0,flagged:0},cutoff:"2026-12-15"});
  assert.match(r.text,/no saved item counts yet/);
  r = await render([{id:2}],{summary:{rows:1,out:0,low:0,overdue:0,flagged:0},cutoff:"2026-12-15"});
  assert.match(r.text,/No saved counts need attention/);
  console.log("Daily dashboard: 6 synthetic scenarios passed.");
})().catch(error => { console.error(error); process.exitCode=1; });
