const fs = require("node:fs");
const vm = require("node:vm");
const assert = require("node:assert/strict");
const src = fs.readFileSync("musicflow/server/web/app.js", "utf8");
const html = fs.readFileSync("musicflow/server/web/index.html", "utf8");
function element() {
  return {children: [], append(...items) { this.children.push(...items); },
    replaceChildren() { this.children = []; }, focus() {}, setAttribute() {}, scrollIntoView() {}};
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
  if (path === "radio/github") return [{name: "Country FM", country: "FI", codec: "Unverified",
    url: "https://example.org:8888/live", host: "example.org", allowed: true}];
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
const commands = [];
const context = { $, URL, api, document: {createElement: element},
  cmd: (action, value) => commands.push([action, value]),
  confirm: () => allow };
vm.runInNewContext(src.slice(src.indexOf("const radioCard"), src.indexOf('$("scan").onclick')), context);
function playback(s) {
  const ui = {s, $, nomSource: () => "Network"};
  vm.runInNewContext(src.slice(src.indexOf("// lecture"), src.indexOf('const poch =')), ui);
  return $("subtitle").textContent;
}
async function test() {
  const speaker = {online: false, play: {state: "playing", title: "Old station"}};
  assert.equal(playback(speaker), "Offline");
  speaker.recovering = true;
  assert.equal(playback(speaker), "Offline · reconnecting…");
  speaker.online = true;
  speaker.play.state = "buffering";
  assert.equal(playback(speaker), "buffering…");
  speaker.play.state = "error";
  assert.equal(playback(speaker), "Playback error");
  $("radio-card").hidden = true;
  context.selectSource(5, 5);
  await new Promise(resolve => setImmediate(resolve));
  assert.equal($("radio-card").hidden, false);
  assert(!html.includes('<details id="discover"'));
  context.selectSource(0, 0);
  assert.equal($("radio-card").hidden, true);
  assert.equal(commands.length, 0);
  context.selectSource(5, 0);
  context.selectSource(0, 5);
  assert.deepEqual(commands, [["function", 5], ["function", 0]]);
  assert.equal($("radio-card").hidden, true);
  assert(!html.includes('id="open-url"'));
  await context.openRadio();
  $("manual-radio").onclick();
  assert.equal($("station-editor").hidden, false);
  $("cancel-station").onclick();
  assert.equal($("station-editor").hidden, true);
  assert.equal($("gateway-version").textContent, "vtest");
  const list = $("radio-favorites");
  assert.equal(list.children.length, 0);
  $("manual-radio").onclick();
  $("station-name").value = old.name;
  $("url").value = old.url;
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
  $("github-radio").checked = true;
  $("github-radio").onchange();
  $("search-name").value = "";
  await $("search-radio").onclick();
  assert.match(results.children[0].textContent, /Country FM/);
  console.log("PASS discovery, favorites controls and gateway version");
}
test().catch(error => { console.error(error); process.exitCode = 1; });
