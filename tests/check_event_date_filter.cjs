// Run with the generated index.html containing the 2026-12-09 pilot events.
// Execute the actual inline filter in a small DOM harness (no network or browser needed).
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const html = fs.readFileSync(process.argv[2], "utf8");
const scripts = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)];
const filter = scripts.find(([, js]) => js.includes("function matchesDate("));
assert(filter, "date filter script missing");
class Element {
  constructor(value = "") { this.value = value; this.handlers = {}; this.hidden = false; }
  addEventListener(name, fn) { this.handlers[name] = fn; }
  fire(name) { this.handlers[name](); }
}
const cards = [...html.matchAll(/<article class="guide-card" ([^>]+)>/g)].map(([, attr]) => {
  const card = new Element();
  card.dataset = Object.fromEntries([...attr.matchAll(/data-([a-z-]+)="([^"]*)"/g)].map(
    ([, name, value]) => [name.replace(/-([a-z])/g, (_, c) => c.toUpperCase()), value.replace(/&#34;/g, '"')]));
  return card;
});
const controls = Object.fromEntries(
  ["searchInput","citySelect","typeSelect","startDate","endDate","showEnded",
   "resultCount","emptyState","loadMore","clearSearch","resetFilters","emptyReset"]
    .map(id=>[id,new Element(id.endsWith("Select")?"all":"")]));
vm.runInNewContext(filter[1], {
  document:{getElementById:id=>controls[id], querySelectorAll:q=>q===".guide-card"?cards:[]}
});
function dates(a,b) {
  controls.startDate.value=a;controls.endDate.value=b;controls.endDate.fire("change");
}
const gorey=cards.find(c=>c.dataset.search.includes("ゴーリー"));
const craft=cards.find(c=>c.dataset.search.includes("クラフト展"));
const serizawa=cards.find(c=>c.dataset.search.includes("芹沢デザイン"));
assert(!gorey.hidden, "unfiltered exhibit remains visible");
for(const [date,expected] of [["2026-12-30",true],["2027-01-01",true],["2027-01-02",false],
                            ["2027-01-04",true],["2027-01-11",false]]) {
  dates(date,date);assert.equal(gorey.hidden,expected,date);
}
dates("2026-12-28","2027-01-01");assert(gorey.hidden,"only closed days");
dates("2026-12-28","2027-01-02");assert(!gorey.hidden,"range includes an open day");
dates("2026-12-12","2026-12-12");assert(!craft.hidden&&!serizawa.hidden,"regular and legacy events");
dates("2027-01-12","2027-01-11");assert(gorey.hidden,"inverted date range");
console.log("10 generated-page assertions passed");
