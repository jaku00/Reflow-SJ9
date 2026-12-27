const fs = require("node:fs");
const vm = require("node:vm");
const assert = require("node:assert/strict");
const src = fs.readFileSync("musicflow/server/web/app.js", "utf8");
const html = fs.readFileSync("musicflow/server/web/index.html", "utf8");
function element() {
  return {children: [], append(...items) { this.children.push(...items); },
    replaceChildren() { this.children = []; }, focus() {}};
}
const fields = {};
function $(id) {
  assert(html.includes('id="' + id + '"'), id);
  return fields[id] ||= element();
}
const old = {name: "Previous", url: "https://radio.example/test"};
let stored = [], allow = false;
async function api(path, body) {
  if (path === "info") return {version: "test", relay_enabled: true};
  if (path === "radio/search") return [{name: "<Radio>", country: "FI", codec: "AAC",
    url: "https://radio.example/live", host: "radio.example", allowed: true}];
  if (path === "favorites/add") stored = [{...body, id: 1, revision: 1}];
  if (path === "favorites/edit") stored = [{...body, revision: 2}];
  if (path === "favorites/delete") {
    assert.equal(body.revision, 2);
    stored = [];
  }
  return stored;
}
const context = { $, URL, api, document: {createElement: element},
  Panneau: class { corps = {}; ouvrir() {} },
  confirm: () => allow, localStorage: {getItem: () => JSON.stringify([old])} };
vm.runInNewContext(src.slice(src.indexOf("const panneauUrl"), src.indexOf('$("scan").onclick')), context);
async function test() {
  await $("open-url").onclick();
  assert.equal($("gateway-version").textContent, "vtest");
  const list = $("radio-favorites");
  assert.equal(list.children.length, 0);
  $("browser-list").children[0].onclick();
  assert.equal(stored.length, 0);
  await $("save-station").onclick();
  assert.equal(stored[0].url, old.url);
  list.children[0].children[1].onclick();
  $("station-name").value = "<b>New</b>";
  await $("save-station").onclick();
  assert.equal(list.children[0].children[0].textContent, "▶ <b>New</b>");
  list.children[0].children[2].onclick();
  assert.equal(stored.length, 1);
  allow = true;
  list.children[0].children[2].onclick();
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(list.children.length, 0);
  $("search-name").value = "Radio";
  $("search-country").value = "FI";
  await $("search-radio").onclick();
  const results = $("search-results");
  assert.match(results.children[0].textContent, /<Radio>/);
  results.children[0].onclick();
  assert.equal(stored.length, 0);
  assert.equal($("url").value, "https://radio.example/live");
  await $("save-station").onclick();
  assert.equal(stored[0].name, "<Radio>");
  assert.equal(results.children[0].disabled, true);
  console.log("PASS discovery, favorites controls and gateway version");
}
test().catch(error => { console.error(error); process.exitCode = 1; });
