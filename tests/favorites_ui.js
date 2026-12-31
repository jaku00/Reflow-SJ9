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
const played = [];
const context = { $, URL, api, document: {createElement: element},
  cmd: (action, value, name) => { if (action.startsWith("play_")) played.push([action, value, name]); else commands.push([action, value]); },
  bulle() {},
  confirm: () => allow };
vm.runInNewContext(src.slice(src.indexOf("const radioCard"), src.indexOf('$("scan").onclick')), context);
function playback(s) {
  const ui = {s, $, showCast() {}, nomSource: () => "Network", nowPlaying: null, describeNow: () => ({radio: false})};
  vm.runInNewContext(src.slice(src.indexOf("// lecture"), src.indexOf('const poch =')), ui);
  return $("subtitle").textContent;
}
async function diagnostics() {
  const online = {id: "x", online: true, function: 0, play: {state: "stopped"}};
  let info = {relay: {active: false, state: "stopped"}}, failure = null, bubble = "", during = "";
  const ui = {$, bulle: text => { bubble = text; }, update() {}, describeRelay() {}, encodeURIComponent,
    render() {}, current: "x", speakers: new Map([["x", online]]),
    api: async path => {
      if (path === "info") return info;
      during = $("transfer-status").textContent;
      if (failure) throw failure;
      return {};
    }};
  const start = src.indexOf("async function cmd("), end = src.indexOf("function limite(");
  assert(start > 0 && end > start);
  vm.runInNewContext(src.slice(start, end), ui);
  const status = () => $("transfer-status").textContent, error = () => $("playback-error").textContent;
  const relay = (state, more = {}) => ({active: true, state, sent: 0, clients: 0, error: null, ...more});
  const show = (r, s = online) => ui.diagnose(r, s, "");
  $("radio-card").hidden = true;

  assert.match(show(relay("connecting")).text, /^Connecting/);
  assert.match(show(relay("connecting", {error: "Lost"})).text, /retrying/);
  assert.equal(show(relay("connecting", {error: "Lost"})).error, "Lost");
  assert.match(show(relay("buffering")).text, /waiting for the speaker/);
  assert.match(show(relay("transferring", {sent: 9})).text, /does not confirm audible sound/);
  assert.equal(show(relay("buffering", {sent: 9})).text, "Stopped");
  const playing = {...online, play: {state: "playing"}};
  assert.match(show(relay("buffering", {sent: 9}), playing).text, /not reading/);
  assert.match(show({active: false, state: "stopped"}, playing).text, /cannot observe/);
  assert.equal(show({active: false, state: "failed", error: "Broken"}).text, "Failed");
  assert.equal(show({active: false, state: "failed", error: "Broken"}).error, "Broken");
  assert.equal(show({active: false, state: "stopped"}).text, "Stopped");
  assert.equal(show({active: false}, {...playing, function: 6}).text, "");
  assert.equal(show(relay("transferring"), {...online, online: false}).text, "");
  assert.match(show(relay("transferring"), {...online, recovering: true}).text, /waiting to resume/);
  assert.equal(ui.diagnose(null, undefined, "").text, "");
  const broken = show(relay("transferring"), {...online, play: {state: "error"}});
  assert.equal(broken.text, "Failed");
  assert.match(broken.error, /playback error/);

  // A rejected command stays visible, even with "unreachable" in a station error.
  failure = Object.assign(new Error("Station unreachable"), {status: 502});
  assert.equal(await ui.cmd("play_relay", "u"), false);
  await new Promise(resolve => setImmediate(resolve));
  assert.match(during, /^Connecting/);
  assert.equal(bubble, "Error: Station unreachable");
  assert.equal(status(), "Failed");
  assert.equal(error(), "Station unreachable");
  assert.equal($("playback-error").hidden, false);
  // A failed volume command must not replace it. A successful retry clears it.
  failure = Object.assign(new Error("Speaker unreachable or offline"), {status: 503});
  await ui.cmd("volume", 5);
  assert.equal(bubble, "Speaker offline");
  assert.equal(error(), "Station unreachable");
  failure = null;
  info = {relay: relay("buffering")};
  assert.equal(await ui.cmd("play_relay", "u"), true);
  await new Promise(resolve => setImmediate(resolve));
  assert.match(status(), /^Buffering/);
  assert.equal(error(), "");
  assert.equal($("playback-error").hidden, true);
  // An error here also clears when another client starts a station.
  info = {relay: {active: false, state: "stopped"}};
  failure = Object.assign(new Error("Blocked"), {status: 502});
  await ui.cmd("play_relay", "u");
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(error(), "Blocked");
  info = {relay: relay("transferring", {sent: 9})};
  await ui.pollRelay();
  assert.equal(error(), "");
  assert.match(status(), /^Audio transfer/);
}
function nowPlayingCard() {
  const ui = {};
  const start = src.indexOf("let nowPlaying = null"), end = src.indexOf("function limite(");
  assert(start > 0 && end > start);
  vm.runInNewContext(src.slice(start, end), ui);
  const s = {online: true}, value = (v, origin) => ({value: v, origin});
  const now = {path: "relay", station: "<b>YleX</b>", title: "<i>Song</i>", artist: "Artist", quality: {
    codec: value("AAC", "reported"), bitrate: value(192, "estimated"), channels: value(2, "detected"), sample_rate: value(44100, "detected")}};
  const card = ui.describeNow(now, s);
  assert.deepEqual([card.radio, card.station, card.title, card.subtitle], [true, "<b>YleX</b>", "<i>Song</i>", "Artist"]);
  assert.equal(card.summary, "AAC · ~192 kbps · Stereo");
  assert.equal(card.details.codec, "AAC · reported by the station");
  assert.equal(card.details.bitrate, "~192 kbps · estimated from the audio");
  assert.equal(card.details["sample-rate"], "44.1 kHz · read from the audio");
  const plain = ui.describeNow({path: "relay", station: null, title: null, artist: null, quality: {codec: value("MP3", "reported"), bitrate: null}}, s);
  assert.deepEqual([plain.station, plain.title, plain.subtitle, plain.summary, plain.details.bitrate],
    ["Internet radio", "Live broadcast", "No track details from station", "MP3", "Unknown"]);
  assert.equal(ui.describeNow({...now, title: "One line", artist: null}, s).subtitle, "");
  const direct = ui.describeNow({path: "direct", station: "YleX", title: null, quality: {}}, s);
  assert.deepEqual([direct.radio, direct.title, direct.summary], [true, "Live broadcast", "Stream details"]);
  assert.equal(ui.describeNow({path: "direct", station: null, quality: {}}, s).radio, false);
  const assistant = ui.describeNow({path: "music_assistant", station: null, quality: {codec: value("FLAC", "reported")}}, s);
  assert.deepEqual([assistant.radio, assistant.summary], [false, "Relay: FLAC"]);
  assert.match(assistant.details.source, /original source quality is unknown/);
  for (const [entry, speaker] of [[null, s], [now, {online: false}], [now, undefined]]) {
    assert.equal(ui.describeNow(entry, speaker).radio, false);
    assert.equal(ui.describeNow(entry, speaker).summary, "");
  }
  for (const [name, letters] of [["YleX", "Y"], ["Raadio 2", "R2"], ["öö-äär fm", "ÖÄ"], ["...", ""]]) assert.equal(ui.initials(name), letters);
  assert(!/lossless|\bHD\b/i.test(src.slice(start, end)));
}
async function test() {
  nowPlayingCard();
  await diagnostics();
  const cast = {online: true, function: 14, play: {app: "Spotify", state: "playing",
    title: "<Track>", artist: "Artist", album: "Album", duration: 181}};
  playback(cast);
  assert.equal($("title").textContent, "<Track>");
  assert.equal($("spotify-status").textContent, "Playing · 3:01");
  assert.equal($("spotify-header").hidden, false);
  assert.equal($("transport").hidden, true);
  assert.equal($("playpause").disabled, true);
  assert.equal($("stop-row").hidden, true);
  assert.equal($("spotify-controls").hidden, false);
  const requests = [];
  const remote = {$, meta: {spotify_cast: true}, api: async path => {
    requests.push(path);
    return {controls: path.endsWith("pause") ? ["play"] : ["pause", "next"]};
  }};
  vm.runInNewContext(src.slice(src.indexOf("let castKey"), src.indexOf("function renderEnceintes")), remote);
  await remote.showCast({id: "demo", ...cast}, true);
  assert.equal($("cast-pause").hidden, false);
  assert.equal($("cast-previous").hidden, true);
  await $("cast-pause").onclick();
  assert.equal($("cast-play").hidden, false);
  assert.equal($("cast-next").hidden, true);
  assert.deepEqual(requests, ["speakers/demo/cast_status", "speakers/demo/cast_pause"]);
  remote.api = async () => { throw Error("Session ended"); };
  await $("cast-play").onclick();
  assert.equal($("cast-error").textContent, "Session ended");
  assert.equal($("cast-transport").hidden, true);
  const events = {};
  const disconnected = { EventSource: function() { return events; }, speakers: new Map([["demo", cast]]),
    current: "demo", clearTimeout() {}, setTimeout(fn) { fn(); }, bulle() {},
    render: () => playback(disconnected.speakers.get("demo")) };
  vm.runInNewContext(src.slice(src.indexOf("let connTimer"), src.indexOf("function update(state)")), disconnected);
  disconnected.connecter();
  events.onerror();
  assert.equal($("spotify-header").hidden, true);
  assert.equal($("spotify-status").textContent, "");
  cast.play.state = "paused";
  assert.equal(playback(cast), "Artist — Album");
  assert.equal($("spotify-status").textContent, "Paused · 3:01");
  playback({...cast, play: {app: "Spotify", state: "playing"}});
  assert.equal($("title").textContent, "Spotify");
  assert.equal($("spotify-status").textContent, "Playing");
  for (const change of [{online: false}, {function: 0}, {function: 8},
    {play: {...cast.play, state: "stopped"}}, {play: {...cast.play, state: "error"}}]) {
    playback({...cast, ...change});
    assert.equal($("spotify-header").hidden, true);
    assert.equal($("spotify-status").textContent, "");
    assert.notEqual($("title").textContent, "<Track>");
  }
  playback({...cast, play: {...cast.play, app: "Other"}});
  assert.equal($("spotify-header").hidden, true);
  assert.equal($("transport").hidden, false);
  assert.equal($("playpause").disabled, false);
  assert.equal($("stop-row").hidden, false);
  assert.equal($("spotify-controls").hidden, true);
  const speaker = {online: false, play: {state: "playing", title: "Old station"}};
  assert.equal(playback(speaker), "Offline");
  speaker.recovering = true;
  assert.equal(playback(speaker), "Offline · reconnecting…");
  speaker.online = true;
  speaker.play.state = "stopped";
  assert.equal(playback(speaker), "Reconnecting…");
  speaker.recovering = false;
  assert.equal(playback(speaker), "stopped");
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
  list.children[0].children[0].onclick();
  await context.playStation("https://radio.example/x");
  $("relay-mode").checked = false;
  await context.playStation("https://radio.example/x?token=secret");
  $("relay-mode").checked = true;
  assert.deepEqual(played, [["play_relay", old.url, "<b>New</b>"], ["play_relay", "https://radio.example/x", ""],
    ["play_url", "https://radio.example/x?token=secret", "radio.example"]]);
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
  console.log("PASS now playing, playback diagnostics, discovery, favorites controls and gateway version");
}
test().catch(error => { console.error(error); process.exitCode = 1; });
