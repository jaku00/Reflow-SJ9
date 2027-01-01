"use strict";
// Reflow — web interface. Background and pointer effects: theme.js.

const $ = (id) => document.getElementById(id);
const calme = matchMedia("(prefers-reduced-motion: reduce)");
const speakers = new Map();
let meta = { functions: {}, eq_presets: {} };
let current = null;
let preferred = null; // dernière enceinte choisie, restaurée dès qu'elle réapparaît
try { preferred = localStorage.getItem("mf.speaker"); } catch (e) { /* navigation privée */ }

document.addEventListener("touchstart", () => {}, { passive: true }); // active :active sur iOS

/* ================================================================== mouvement
   Ressort amorti critique (aucun rebond, comme le veut la DA) ; repart de la valeur courante,
   donc interruptible à tout moment. */
function spring({ from, to, velocity = 0, response = 0.35, precision = 0.5, onUpdate, onDone }) {
  if (calme.matches) { onUpdate(to); onDone && onDone(); return { stop() {} }; }
  const k = (2 * Math.PI / response) ** 2, c = (4 * Math.PI) / response; // amortissement 1
  const st = { value: from, velocity, stop() { cancelAnimationFrame(raf); } };
  let last = performance.now();
  let raf = requestAnimationFrame(function frame(now) {
    const dt = Math.min(0.064, (now - last) / 1000); last = now;
    const n = Math.max(1, Math.ceil(dt / 0.004)), h = dt / n;
    for (let i = 0; i < n; i++) { st.velocity += (-k * (st.value - to) - c * st.velocity) * h; st.value += st.velocity * h; }
    if (Math.abs(st.value - to) < precision && Math.abs(st.velocity) < precision * 10) { onUpdate(to); onDone && onDone(); return; }
    onUpdate(st.value);
    raf = requestAnimationFrame(frame);
  });
  return st;
}
const project = (v, d = 0.998) => (v / 1000) * d / (1 - d);           // élan d'un geste
const elastique = (over, dim, c = 0.55) => (over * dim * c) / (dim + c * Math.abs(over));
function vitesse(points) {
  const now = performance.now(), r = points.filter((p) => now - p.t < 100);
  if (r.length < 2) return 0;
  const a = r[0], b = r[r.length - 1];
  return b.t > a.t ? ((b.v - a.v) / (b.t - a.t)) * 1000 : 0;
}

/* ================================================================== curseur
   Glisser relatif (respecte l'endroit saisi), appui court = saut, résistance aux extrémités, clavier. */
class Curseur {
  constructor(el, { min = 0, max = 100, step = 1, centre = null, format, onInput, onChange }) {
    Object.assign(this, { el, min, max, step, centre, format, onInput, onChange, value: min, actif: false });
    el.setAttribute("role", "slider"); el.tabIndex = 0;
    el.setAttribute("aria-valuemin", min); el.setAttribute("aria-valuemax", max);
    el.innerHTML = '<div class="curseur-piste"><div class="curseur-plein"></div>' +
      (centre !== null ? '<div class="curseur-centre"></div>' : "") + '<div class="curseur-bouton"></div></div>';
    this.piste = el.firstChild;
    this.plein = this.piste.querySelector(".curseur-plein");
    this.bouton = this.piste.querySelector(".curseur-bouton");
    el.addEventListener("pointerdown", (e) => this.down(e));
    el.addEventListener("pointermove", (e) => this.move(e));
    el.addEventListener("pointerup", (e) => this.up(e));
    el.addEventListener("pointercancel", (e) => this.up(e));
    el.addEventListener("keydown", (e) => this.key(e));
    this.render();
  }
  clamp(v) { return Math.min(this.max, Math.max(this.min, Math.round((v - this.min) / this.step) * this.step + this.min)); }
  set(v) { if (this.actif || v == null) return; this.value = this.clamp(v); this.render(); }
  render() {
    const span = this.max - this.min, p = (this.value - this.min) / span;
    const c = this.centre === null ? 0 : (this.centre - this.min) / span;
    this.plein.style.left = Math.min(p, c) * 100 + "%";
    this.plein.style.width = Math.abs(p - c) * 100 + "%";
    this.bouton.style.left = p * 100 + "%";
    this.el.setAttribute("aria-valuenow", this.value);
    this.el.setAttribute("aria-valuetext", this.format ? this.format(this.value) : String(this.value));
  }
  emit(v, fin) {
    if (v !== this.value) { this.value = v; this.render(); this.onInput && this.onInput(v); }
    if (fin) this.onChange && this.onChange(this.value);
  }
  etirer(px, cote) {
    this.piste.style.transformOrigin = cote < 0 ? "right center" : "left center";
    this.piste.style.transform = px ? `scaleX(${1 + px / this.largeur})` : "";
  }
  down(e) {
    if (e.button > 0) return;
    this.el.setPointerCapture(e.pointerId);
    this.anim && this.anim.stop(); this.etirer(0);
    const r = this.piste.getBoundingClientRect();
    Object.assign(this, { actif: true, largeur: r.width, gauche: r.left, x0: e.clientX, v0: this.value, t0: performance.now(), bouge: false });
    this.el.classList.add("actif");
  }
  move(e) {
    if (!this.actif) return;
    const dx = e.clientX - this.x0;
    if (Math.abs(dx) > 3) this.bouge = true;
    if (!this.bouge) return;
    const span = this.max - this.min, brut = this.v0 + (dx / this.largeur) * span;
    const over = brut < this.min ? brut - this.min : brut > this.max ? brut - this.max : 0;
    this.depasse = elastique((over / span) * this.largeur, this.largeur);
    this.etirer(Math.abs(this.depasse), Math.sign(over));
    this.emit(this.clamp(brut), false);
  }
  up(e) {
    if (!this.actif) return;
    this.actif = false; this.el.classList.remove("actif");
    if (!this.bouge && performance.now() - this.t0 < 350 && e.type === "pointerup") {
      this.emit(this.clamp(this.min + ((e.clientX - this.gauche) / this.largeur) * (this.max - this.min)), false);
    }
    if (this.depasse) {
      const cote = Math.sign(this.depasse);
      this.anim = spring({ from: Math.abs(this.depasse), to: 0, response: 0.3, precision: 0.2, onUpdate: (v) => this.etirer(v, cote) });
      this.depasse = 0;
    }
    this.emit(this.value, true);
  }
  key(e) {
    const grand = (this.max - this.min) / 10;
    const pas = { ArrowRight: this.step, ArrowUp: this.step, ArrowLeft: -this.step, ArrowDown: -this.step, PageUp: grand, PageDown: -grand };
    let v;
    if (e.key in pas) v = this.value + pas[e.key];
    else if (e.key === "Home") v = this.min;
    else if (e.key === "End") v = this.max;
    else return;
    e.preventDefault();
    this.emit(this.clamp(v), true);
  }
}

/* ================================================================== API */
async function api(path, body) {
  const res = await fetch("api/" + path, {
    method: body === undefined ? "GET" : "POST",
    headers: { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw Object.assign(new Error(data.error || res.statusText), { status: res.status });
  return data;
}
async function cmd(action, value, name) {
  if (!current) { bulle("No speaker selected"); return false; }
  const lecture = action === "play_relay" || action === "play_url";
  if (lecture) playbackStarted(action, name);
  try {
    const state = await api(`speakers/${encodeURIComponent(current)}/${action}`, name ? { value, name } : { value });
    if (["stop", "function", "previous", "next"].includes(action)) nowPlaying = null;
    if (state && state.id) update(state);
    if (lecture || action === "stop" || action === "function") playbackSettled();
    return true;
  } catch (e) {
    const texte = e.status === 503 ? "Speaker offline" : e.message;
    bulle(e.status === 503 ? texte : "Error: " + texte);
    if (lecture) playbackSettled(e.status === 503 ? "The speaker is offline or unreachable. Check its power and network." : texte);
    return false;
  }
}

/* ================================================================== playback diagnostics
   Only report what the gateway or the speaker observed. Sent bytes never prove audible sound. */
let relayInfo = null;      // last relay entry from /api/info
let relayWasActive = null; // detects a session started by any client
let commandError = "";     // last rejected playback command from this page
let pollId = 0;            // drops replies older than the latest command
function diagnose(relay, s, rejected) {
  const r = relay || {}, play = s?.online ? s.play?.state : "offline";
  const failed = r.state === "failed";
  let text = "", error = rejected || (failed || r.state === "connecting" ? r.error : "") || "";
  if (r.state === "connecting") {
    text = r.error ? "Connecting · retrying the stream" : "Connecting to the stream…";
  } else if (play === "offline") {
    text = "";
  } else if (play === "error" && s.function === 0) {
    text = "Failed";
    error = error || "The speaker reported a playback error. Start the station again or try an MP3 stream.";
  } else if (s.recovering) {
    text = "Connecting · waiting to resume the station";
  } else if (r.active) {
    const idle = r.state === "buffering" && r.sent > 0;
    text = r.state === "transferring" ? "Audio transfer · the gateway is sending data. This does not confirm audible sound."
      : idle && play === "paused" ? "Paused"
      : idle && play === "stopped" ? "Stopped"
      : idle ? "Buffering · the speaker is not reading audio right now"
      : "Buffering · waiting for the speaker to request audio";
  } else if (failed || rejected) {
    text = "Failed";
  } else if (s.function === 0) {
    text = { playing: "The speaker reports playing. The gateway cannot observe audio transfer for this source.",
      buffering: "Buffering · reported by the speaker", reconnecting: "Connecting to the speaker…",
      stopped: "Stopped" }[play] || "";
  }
  return { text, error };
}
function renderDiagnosis() {
  const { text, error } = diagnose(relayInfo, speakers.get(current), commandError);
  for (const [id, value] of [["transfer-status", text], ["playback-error", error]]) {
    const el = $(id);
    if (el.textContent !== value) el.textContent = value; // live regions: announce changes only
    el.hidden = !value;
  }
}
function playbackStarted(action, name) {
  nowPlaying = { path: action === "play_url" ? "direct" : "relay", station: name || null };
  render();
  pollId++;
  commandError = "";
  relayWasActive = null;
  relayInfo = { active: true, state: "connecting" };
  renderDiagnosis();
}
function playbackSettled(error = "") {
  commandError = error;
  relayWasActive = null;
  if (error) { relayInfo = nowPlaying = null; render(); } // otherwise keep the pending state until the next reply
  renderDiagnosis();
  return pollRelay();
}
async function pollRelay() {
  const id = ++pollId;
  try {
    const info = await api("info");
    if (id !== pollId) return;
    relayInfo = info.relay;
    const now = info.now_playing || null;
    const enabled = info.artwork === true;
    const changed = enabled !== picturesEnabled;
    picturesEnabled = enabled;
    if (changed || JSON.stringify(now) !== JSON.stringify(nowPlaying)) { nowPlaying = now; render(); }
    if (relayInfo.active && relayWasActive === false) commandError = "";
    relayWasActive = !!relayInfo.active;
    renderDiagnosis();
    if (!$("radio-card").hidden) describeRelay(info);
  } catch (e) { /* the event stream reports a lost gateway */ }
}

/* ================================================================== station, track and stream format
   Station text is untrusted: only ever assign it to textContent. */
let picturesEnabled = false;
let nowPlaying = null; // now_playing from /api/info, null without a station session
function describeNow(now, s) {
  const none = { radio: false, summary: "" };
  if (!now || !s?.online) return none;
  const assistant = now.path === "music_assistant", direct = now.path === "direct", q = now.quality || {};
  const from = { reported: assistant ? "reported by Music Assistant" : "reported by the station",
    detected: "read from the audio", estimated: "estimated from the audio" };
  const formats = {
    codec: v => v, bitrate: v => v + " kbps",
    channels: v => ({ 1: "Mono", 2: "Stereo" })[v] || v + " channels", sample_rate: v => v / 1000 + " kHz" };
  const text = key => q[key] ? (q[key].origin === "estimated" ? "~" : "") + formats[key](q[key].value) : "";
  const detail = key => q[key] ? text(key) + " · " + from[q[key].origin] : "Unknown";
  const known = ["codec", "bitrate", "channels"].map(text).filter(Boolean).join(" · ");
  return {
    radio: !assistant && (!direct || !!now.station),
    station: now.station || "Internet radio",
    title: now.title || "Live broadcast",
    subtitle: now.title ? now.artist || "" : direct ? "Track details need relay playback" : "No track details from station",
    summary: !known ? "Stream details" : assistant ? "Relay: " + known : known,
    details: { codec: detail("codec"), bitrate: detail("bitrate"), channels: detail("channels"), "sample-rate": detail("sample_rate"),
      source: assistant ? "Format Music Assistant sends to the gateway. The original source quality is unknown."
        : direct ? "The speaker opens the station itself. The gateway cannot see the format."
        : "Station stream, forwarded without conversion." },
  };
}
function initials(name) {
  return name.split(/[^\p{L}\p{N}]+/u).filter(Boolean).slice(0, 2).map(word => [...word][0]).join("").toUpperCase();
}
const tint = name => [...name].reduce((hash, c) => (hash * 31 + c.codePointAt(0)) % 9973, 0) % 4;
function limite(fn, ms = 150) {
  let last = 0, timer = null, attente;
  return (v) => {
    attente = v;
    const w = last + ms - Date.now();
    if (w <= 0) { last = Date.now(); fn(v); }
    else if (!timer) timer = setTimeout(() => { timer = null; last = Date.now(); fn(attente); }, w);
  };
}

/* ================================================================== bulle d'information */
let bulleTimer, bulleFixe = false;
function bulle(texte, fixe = false) {
  const el = $("hud");
  clearTimeout(bulleTimer); bulleFixe = fixe;
  el.textContent = texte; el.classList.add("visible");
  if (!fixe) bulleTimer = setTimeout(() => el.classList.remove("visible"), 2400);
}
function bulleCacher() { if (bulleFixe) { bulleFixe = false; $("hud").classList.remove("visible"); } }

/* ================================================================== temps réel */
let connTimer;
function connecter() {
  const es = new EventSource("api/events");
  es.onopen = () => { clearTimeout(connTimer); bulleCacher(); };
  es.onerror = () => {
    clearTimeout(connTimer);
    connTimer = setTimeout(() => {
      // Reconnecting sends a fresh state snapshot. Don't leave a stale Cast session onscreen.
      const s = speakers.get(current);
      if (s?.function === 14 && s.play?.app === "Spotify") {
        speakers.set(current, {...s, online: false, play: {}});
        render();
      }
      bulle("Connecting to server…", true);
    }, 1500);
  };
  es.onmessage = (ev) => {
    const m = JSON.parse(ev.data);
    if (m.type === "state") update(m.state);
  };
}
function update(state) {
  const before = speakers.get(state.id);
  speakers.set(state.id, state);
  // The gateway decides whether a station session still applies after such a change.
  if (before && (before.online !== state.online || before.function !== state.function || before.play?.state !== state.play?.state)) pollRelay();
  if (preferred && speakers.has(preferred)) current = preferred;
  else if (!current || !speakers.has(current)) current = state.id;
  renderEnceintes();
  if (state.id === current) render();
}

/* ================================================================== affichage */
const ICONES = { 0: "wifi", 1: "bt", 2: "jack", 3: "jack", 4: "optical", 5: "cloud", 6: "tv", 7: "tv", 8: "note", 9: "optical",
  10: "tv", 11: "tv", 12: "tv", 13: "mic", 14: "cast", 15: "optical", 16: "optical", 17: "usb", 200: "alarm" };
const icone = (f) => "#i-" + (ICONES[f] || "note");
const nomSource = (f) => meta.functions[f] || "Source " + f;
const signe = (n) => (n > 0 ? "+" : "") + n;
const nb = (x) => (window.reflowTheme && window.reflowTheme.nb ? window.reflowTheme.nb(x) : String(x));

let castKey = "", castBusy = false, castGeneration = 0;
const castActions = ["previous", "play", "pause", "next"];
function showCast(s, active) {
  const key = active && meta.spotify_cast
    ? JSON.stringify([s.id, s.play.state, s.play.title, s.play.artist]) : "";
  if (key === castKey) return;
  castKey = key;
  castGeneration++;
  if (!castBusy) return checkCast();
}
async function castRequest(path, status, generation) {
  // Several dashboards receive the same speaker event at once. Stagger reads,
  // but never send a transport command twice, even if its reply was lost.
  const delays = [250, 500, 1000, 2000, 4000];
  for (const delay of delays) {
    try {
      return await api(path, {});
    } catch (e) {
      if (!status || e.status !== 429 || generation !== castGeneration) throw e;
      await new Promise(resolve => setTimeout(resolve, delay + Math.random() * 150));
      if (generation !== castGeneration) return;
    }
  }
  return api(path, {});
}
async function checkCast(action = "status") {
  if (castBusy) return;
  const key = castKey;
  const generation = castGeneration;
  const status = action === "status";
  $("cast-help").hidden = true;
  $("cast-error").hidden = $("cast-retry").hidden = true;
  if (status) $("cast-transport").hidden = true;
  $("cast-fallback").hidden = !!key;
  if (!key) return;
  castBusy = true;
  for (const name of castActions) $("cast-" + name).disabled = true;
  try {
    const id = JSON.parse(key)[0];
    const result = await castRequest(`speakers/${encodeURIComponent(id)}/cast_${action}`, status, generation);
    if (generation !== castGeneration) return;
    const {controls} = result;
    for (const name of castActions) {
      const button = $("cast-" + name);
      button.hidden = !controls.includes(name);
      button.disabled = button.hidden;
      button.onclick = () => checkCast(name);
    }
    $("cast-transport").hidden = !controls.length;
    $("cast-retry").hidden = $("cast-fallback").hidden = !!controls.length;
  } catch (e) {
    if (generation !== castGeneration) return;
    $("cast-transport").hidden = true;
    $("cast-help").hidden = !["Cast certificate mismatch", "Cast device identity mismatch", "Cast device authentication failed"].includes(e.message);
    $("cast-error").textContent = e.message;
    $("cast-error").hidden = $("cast-retry").hidden = $("cast-fallback").hidden = false;
  } finally {
    castBusy = false;
    $("cast-retry").onclick = () => checkCast();
    if (generation !== castGeneration) return checkCast(); // only refresh capabilities
  }
}

let pictureKey = "", pictureGeneration = 0;
function safePicture(data) {
  return typeof data === "string" && data.length <= 1500000 &&
    /^data:image\/(?:jpeg|png);base64,[A-Za-z0-9+/]+={0,2}$/.test(data);
}
async function showPictures(media) {
  const key = JSON.stringify(media);
  if (key === pictureKey) return;
  pictureKey = key;
  const generation = ++pictureGeneration;
  const cover = $("cover-image"), artist = $("artist-image"), logo = $("station-image");
  const badges = $("picture-badges");
  badges.hidden = true;
  for (const img of [cover, artist, logo]) {
    img.hidden = true;
    img.removeAttribute("src");
  }
  if (!media) return;
  const current = () => generation === pictureGeneration;
  async function load(kind, name, performer = "") {
    if (!media.enabled || !name || !current()) return "";
    try {
      const result = await api("artwork", {kind, name, artist: performer});
      return safePicture(result.image) ? result.image : "";
    } catch { return ""; }
  }
  async function display(img, data, label, station = false) {
    if (!data || !current()) return false;
    const probe = new Image();
    probe.src = data;
    try { await probe.decode(); } catch { return false; }
    if (!current()) return false;
    img.src = data;
    img.alt = label;
    img.title = label;
    img.classList.toggle("logo", station);
    img.hidden = false;
    if (img !== cover) badges.hidden = false;
    return true;
  }
  const {album, title, artist: performer, station} = media;
  const embedded = safePicture(media.art) ? media.art : "";
  const main = embedded || (performer && (album || title)
    ? load(album ? "ALBUM" : "TRACK", album || title, performer) : "");
  const portrait = performer ? load("ARTIST", performer) : "";
  const hasCover = await display(cover, await main, album || title || "Cover");
  await display(artist, await portrait, performer);
  if (station && current()) {
    await display(hasCover ? logo : cover, await load("STATION", station), station, true);
  }
}

function renderEnceintes() {
  const nav = $("speakers");
  const liste = [...speakers.values()];
  nav.replaceChildren(...(liste.length < 2 ? [] : liste.map((s) => {
    const b = document.createElement("button");
    if (s.id === current) b.setAttribute("aria-current", "page");
    b.innerHTML = `<i class="dot ${s.online ? "ok" : "ko"}"></i>`;
    b.append(s.name);
    b.onclick = () => { current = preferred = s.id; try { localStorage.setItem("mf.speaker", s.id); } catch (e) { /* */ } renderEnceintes(); render(); };
    return b;
  })));
}

function render() {
  const s = speakers.get(current);
  $("empty").hidden = !!s;
  $("speaker").hidden = !s;
  const etat = $("etat");
  if (!s) {
    showPictures(null);
    $("name").textContent = "Music Flow";
    $("meta").textContent = "Looking for speaker…";
    etat.innerHTML = '<i class="dot attente"></i><span>Searching…</span>';
    return;
  }
  document.title = `${s.name} · Music Flow`;
  $("name").textContent = s.name;
  $("meta").textContent = [s.model, { Wired: "wired", Wireless: "Wi-Fi", Mesh: "mesh" }[s.network] || s.network, s.host].filter(Boolean).join(" · ");
  etat.innerHTML = s.online ? '<i class="dot ok vivant"></i><span>Online</span>' : '<i class="dot ko"></i><span>Offline</span>';
  $("speaker").classList.toggle("hors-ligne", !s.online);

  // lecture
  const reported = s.online ? s.play || {} : {state: "offline"};
  const castSession = s.function === 14 && reported.app === "Spotify";
  const spotify = castSession && ["playing", "paused", "buffering"].includes(reported.state);
  // Input and track updates arrive separately. Never show an old Cast title on a new input.
  const play = reported.app === "Spotify" && !spotify
    ? {state: s.function === 14 ? reported.state : "stopped"} : reported;
  $("standard-header").hidden = spotify;
  $("spotify-header").hidden = !spotify;
  // The SJ9 accepts Music Flow transport commands during Spotify Cast but ignores them.
  $("transport").hidden = $("stop-row").hidden = castSession;
  $("playpause").disabled = castSession || !s.online; // also blocks the Space shortcut
  $("spotify-controls").hidden = !spotify;
  showCast(s, spotify);
  $("spotify-status").hidden = !spotify;
  const seconds = play.duration;
  const duration = Number.isSafeInteger(seconds) && seconds > 0 && seconds < 86400
    ? " · " + Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2, "0") : "";
  $("spotify-status").textContent = spotify
    ? ({playing: "Playing", paused: "Paused", buffering: "Buffering"})[play.state] + duration : "";
  const joue = ["playing", "buffering", "reconnecting"].includes(play.state);
  const source = nomSource(s.function);
  const now = describeNow(s.function === 14 ? null : nowPlaying, s);
  $("title").textContent = now.radio ? now.title : play.title || play.app || source;
  const labels = {
    offline: s.recovering ? "Offline · reconnecting…" : "Offline",
    reconnecting: "Reconnecting…", buffering: "buffering…", paused: "paused",
    stopped: s.recovering ? "Reconnecting…" : "stopped", error: "Playback error"
  };
  const details = [play.artist, play.album].filter(Boolean).join(" — ");
  $("subtitle").textContent = spotify ? details || "Google Cast"
    : labels[play.state] || (now.radio ? now.subtitle : details || play.state) || "";
  const poch = $("artwork");
  const active = s.online && ["playing", "paused", "buffering"].includes(play.state);
  const media = now.radio ? nowPlaying : play;
  showPictures(active ? {id:s.id, input:s.function, title:media.title, artist:media.artist,
    album:media.album, station:now.radio && nowPlaying.station_origin !== "host" ? now.station : "",
    art:media.art, enabled:picturesEnabled, spotify} : null);
  const fields = [["Input", spotify ? "Google Cast" : source], ["App", play.app],
    ["Stream", nowPlaying && s.function === 0 ? ({relay:"Radio relay", direct:"Direct", music_assistant:"Music Assistant relay"})[nowPlaying.path] : ""],
    ["Station", now.radio ? now.station : ""], ["Title", media.title], ["Artist", media.artist],
    ["Album", media.album], ["Duration", !now.radio && duration ? duration.slice(3) : ""],
    ["Quality", now.summary ? "" : "Not reported"]];
  $("media-details").hidden = !active;
  $("media-fields").replaceChildren(...fields.filter(([,v]) => active && v).map(([label, value]) => {
    const row = document.createElement("tr");
    for (const [tag, text] of [["th", label], ["td", value]]) {
      const cell = document.createElement(tag);
      cell.textContent = text;
      row.append(cell);
    }
    return row;
  }));
  poch.classList.toggle("spotify-cover", spotify);
  poch.classList.toggle("en-lecture", joue);
  poch.classList.toggle("radio", now.radio);
  $("title").parentNode.classList.toggle("radio", now.radio);
  $("station").hidden = !now.radio;
  $("live-badge").hidden = !now.radio || play.state !== "playing";
  $("station").textContent = now.radio ? now.station : "";
  $("initials").textContent = now.radio ? initials(now.station) : "";
  if (now.radio) poch.dataset.teinte = tint(now.station);
  $("stream-details").hidden = !now.summary;
  $("stream-summary").textContent = now.summary;
  for (const [key, value] of Object.entries(now.details || {})) $("stream-" + key).textContent = value;
  $("art-glyph").setAttribute("href", icone(s.function));
  $("pp-glyph").setAttribute("href", joue ? "#i-pause" : "#i-play");
  $("playpause").setAttribute("aria-label", joue ? "Pause" : "Play");

  renderDiagnosis();

  // volume
  curseurs.volume.set(s.volume);
  if (!curseurs.volume.actif) $("volval").textContent = nb(s.volume);
  $("mute").setAttribute("aria-pressed", !!s.muted);
  $("mute-glyph").setAttribute("href", s.muted ? "#i-mute" : "#i-vol");

  // sources
  const sources = s.functions || [];
  const visible = spotify ? [14, ...sources.filter(f => f !== 14)] : sources;
  $("functions").replaceChildren(...visible.map((f) => {
    const b = document.createElement("button");
    b.className = "tuile incline lueur";
    b.setAttribute("role", "radio");
    b.setAttribute("aria-checked", f === s.function);
    b.innerHTML = `<span class="ic"><svg class="ico-20"><use href="${icone(f)}"/></svg></span><span><b></b><small></small></span>`;
    const casting = spotify && f === 14;
    b.querySelector("b").textContent = casting ? "Spotify" : nomSource(f);
    b.querySelector("small").textContent = casting ? "Google Cast" : f === s.function ? "active" : "available";
    if (casting) {
      b.classList.add("spotify-source");
      b.disabled = true; // status only, never send a fabricated input command
      return b;
    }
    if (f === 5) b.setAttribute("aria-controls", "radio-card");
    b.onclick = () => selectSource(f, s.function);
    return b;
  }));

  // son
  const eq = s.eq || {};
  const atmos = eq.currenteq === 15;
  $("atmos-status").hidden = !atmos;
  $("presets").replaceChildren(...(s.eq_presets || []).map((e) => {
    const b = document.createElement("button");
    b.className = "puce";
    b.setAttribute("role", "radio");
    b.setAttribute("aria-checked", e === eq.currenteq);
    b.textContent = meta.eq_presets[e] || "EQ " + e;
    b.disabled = atmos;
    b.onclick = () => cmd("eq_preset", e);
    return b;
  }));
  for (const [id, cle, c] of [["bass", "bass", 6], ["treble", "treble", 6], ["balance", "lrbal", 20]]) {
    if (eq[cle] === undefined) continue;
    curseurs[id].set(eq[cle]);
    if (!curseurs[id].actif) $(id + "val").textContent = signe(eq[cle] - c);
  }

  // enceinte et à propos
  $("led").checked = !!s.led;
  $("sleep").value = String(s.sleep || 0);
  if (document.activeElement !== $("rename")) $("rename").value = s.name;
  $("about-model").textContent = s.model || "—";
  $("about-network").textContent = { Wired: "Wired", Wireless: "Wi-Fi", Mesh: "Mesh" }[s.network] || s.network || "—";
  $("about-ip").textContent = s.host || "—";
  $("about-fw").textContent = s.firmware || "—";
}

/* ================================================================== barre du haut : heure et fonds */
const FONDS = [
  ["Gradients", [["minuit", "Minuit"], ["aurore", "Aurore"], ["maillage", "Maillage"], ["prisme", "Prisme"], ["ocean", "Océan"],
                ["lagon", "Lagon"], ["emeraude", "Émeraude"], ["rose", "Rose"], ["ambre", "Ambre"], ["crepuscule", "Crépuscule"], ["brume", "Brume"]]],
  ["Simple", [["degrade", "Gris bleuté"], ["graphite", "Graphite"], ["noir", "Noir"]]],
  ["Shapes", [["voiles", "Voiles"], ["voiles-nuit", "Nuit"], ["voiles-graphite", "Ardoise"], ["neon", "Néon"], ["neon-bleu", "Néon bleu"]]],
];
const memo = (k, v) => { try { if (v === undefined) return localStorage.getItem(k); localStorage.setItem(k, v); } catch (e) { return null; } };
function initFonds() {
  const choix = $("choix-fond"), bouton = $("bouton-fond");
  const actuel = memo("reflow-fond") || "minuit";
  let anime = memo("reflow-fond-anime") !== "0";
  choix.innerHTML = FONDS.map(([titre, l]) => `<h4>${titre}</h4><div class="grille-f">${l.map(([id, nom]) =>
    `<button data-fond="${id}" class="f-${id}${id === actuel ? " actif" : ""}" aria-label="Fond ${nom}"><span>${nom}</span></button>`).join("")}</div>`).join("") +
    `<label><input type="checkbox" id="fond-anime" ${anime ? "checked" : ""}> Slow animated gradient</label>`;
  bouton.onclick = (e) => { e.stopPropagation(); bouton.setAttribute("aria-expanded", choix.classList.toggle("ouvert")); };
  document.addEventListener("click", (e) => { if (!choix.contains(e.target)) { choix.classList.remove("ouvert"); bouton.setAttribute("aria-expanded", "false"); } });
  choix.onclick = (e) => {
    const b = e.target.closest("button[data-fond]"); if (!b) return;
    window.reflowTheme.fond(b.dataset.fond, anime);
    choix.querySelectorAll("button[data-fond]").forEach((x) => x.classList.toggle("actif", x === b));
  };
  $("fond-anime").onchange = (e) => {
    anime = e.target.checked; memo("reflow-fond-anime", anime ? "1" : "0");
    window.reflowTheme.fond(memo("reflow-fond") || "minuit", anime);
  };
  const heure = () => { $("heure").textContent = new Date().toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" }); };
  heure(); setInterval(heure, 15000);
}

/* ================================================================== branchements */
const envoyerVolume = limite((v) => cmd("volume", v));
const curseurs = {
  volume: new Curseur($("volume"), { format: (v) => v + " %", onInput: (v) => { $("volval").textContent = nb(v); envoyerVolume(v); }, onChange: envoyerVolume }),
};
for (const [id, max, c] of [["bass", 12, 6], ["treble", 12, 6], ["balance", 40, 20]]) {
  curseurs[id] = new Curseur($(id), { min: 0, max, centre: c, format: (v) => signe(v - c),
    onInput: (v) => { $(id + "val").textContent = signe(v - c); }, onChange: (v) => cmd(id, v) });
}

$("mute").onclick = () => { const s = speakers.get(current); if (s) cmd("mute", !s.muted); };
$("playpause").onclick = () => {
  const s = speakers.get(current); if (!s) return;
  if (!s.online) return;
  const joue = ["playing", "buffering", "reconnecting"].includes(s.play?.state);
  $("artwork").classList.toggle("en-lecture", !joue); // réponse immédiate, le serveur confirme ensuite
  cmd(joue ? "pause" : "play");
};
document.querySelectorAll("[data-act]").forEach((b) => (b.onclick = () => cmd(b.dataset.act)));
$("led").onchange = (e) => cmd("led", e.target.checked);
$("sleep").onchange = (e) => { cmd("sleep", +e.target.value); bulle(+e.target.value ? "Sleep timer set" : "Sleep timer off"); };
$("rename-form").onsubmit = (e) => { e.preventDefault(); $("rename").blur(); };
$("rename").addEventListener("change", () => {
  const v = $("rename").value.trim(), s = speakers.get(current);
  if (v && s && v !== s.name) cmd("rename", v);
});

const radioCard = $("radio-card");
function setRadioVisible(visible) {
  radioCard.hidden = !visible;
}
function selectSource(source, current) {
  if (source === 5) openRadio();
  else setRadioVisible(false);
  if (source !== current) cmd("function", source);
}
$("close-radio").onclick = () => setRadioVisible(false);
$("manual-radio").onclick = () => {
  $("station-editor").hidden = false;
  $("station-name").focus();
};
let relayInitialized = false;
function describeRelay(info) {
  if (info?.version) $("gateway-version").textContent = "v" + info.version;
  const r = info?.relay;
  $("relay-status").textContent = !$("relay-mode").checked
    ? "Direct mode requires the speaker to reach the station."
    : r?.error || (r?.active
      ? (r.mime || "Relay") + " · received " + Math.floor(r.received / 1024) + " KiB · sent " + Math.floor(r.sent / 1024) + " KiB · retries " + r.retries
      : "Public MP3, AAC and AAC+ streams are checked at playback, including redirects.");
}
$("relay-mode").onchange = () => describeRelay();
async function openRadio() {
  const opening = radioCard.hidden;
  setRadioVisible(true);
  radioCard.scrollIntoView({block: "nearest"});
  if (!opening && relayInitialized) return;
  try {
    const info = await api("info");
    $("relay-option").hidden = !info.relay_enabled;
    if (!relayInitialized || !info.relay_enabled) $("relay-mode").checked = !!info.relay_enabled;
    relayInitialized = true;
    describeRelay(info);
    await loadStations();
  } catch (e) { bulle(e.message); }
}
let editing = null;
let stationBusy = false;
function validStream(value) {
  try {
    const u = new URL(value);
    return value.length <= 4096 && !/\s/.test(value) && ["http:", "https:"].includes(u.protocol) && !u.username && !u.password;
  } catch (_) { return false; }
}
async function playStation(url, name = "") {
  if (!validStream(url)) { bulle("Enter a direct HTTP(S) stream URL"); return; }
  const relay = $("relay-mode").checked;
  // The gateway never sees a direct stream, so name it here when the user gave no name.
  if (await cmd(relay ? "play_relay" : "play_url", url, name || (relay ? "" : new URL(url).hostname.slice(0, 80)))) {
    bulle("Playback command sent to speaker");
  }
}
function stationForm(station = null) {
  editing = station?.id ? station : null;
  $("station-name").value = station?.name || "";
  $("url").value = station?.url || "";
  $("save-station").textContent = editing ? "Save changes" : "Add favorite";
  $("station-editor").hidden = !station;
  if (station) {
    $("station-name").focus();
  }
}
function stationButton(label, action) {
  const b = document.createElement("button");
  b.type = "button"; b.className = "bouton"; b.textContent = label;
  b.onclick = () => { if (!stationBusy) action(); };
  return b;
}
let savedUrls = new Set();
let matches = [];
function showMatches() {
  const list = $("search-results");
  list.replaceChildren();
  for (const row of matches) {
    const saved = savedUrls.has(row.url);
    const label = [row.name, row.country, row.codec, row.host,
      saved ? "Saved" : row.allowed ? "Review" : "Review (restricted by relay policy)"].filter(Boolean).join(" / ");
    const button = stationButton(label, () => {
      if (saved) return;
      if ((editing || $("url").value || $("station-name").value) && !confirm("Replace the current form? Saved favorites will stay unchanged.")) return;
      stationForm(row);
      $("station-status").textContent = row.allowed ? "Review the URL, then choose Add favorite." :
        "This stream is restricted by the gateway configuration.";
    });
    button.disabled = saved;
    list.append(button);
  }
}
$("github-radio").onchange = () => {
  const github = $("github-radio").checked;
  $("search-name").placeholder = github ? "Filter by name (optional)" : "Station name";
  $("search-country").setAttribute("aria-label", github ? "Country code (required)" : "Country code (optional)");
  $("search-help").textContent = github
    ? "GitHub receives only the country code. Filter locally or leave the name blank for up to 20 stations."
    : "Radio Browser receives the station name and optional country.";
  matches = [];
  showMatches();
  $("search-status").textContent = "";
};
$("search-radio").onclick = async () => {
  const button = $("search-radio"), status = $("search-status");
  if (button.disabled) return;
  const name = $("search-name").value.trim(), country = $("search-country").value.trim();
  matches = [];
  showMatches();
  const github = $("github-radio").checked;
  if (github && !/^[a-z]{2}$/i.test(country)) {
    status.textContent = "Enter a country code such as EE or FI.";
    return;
  }
  if (!github && (name.length < 2 || !/^([a-z]{2})?$/i.test(country))) {
    status.textContent = "Enter a station name and optionally a two-letter country code.";
    return;
  }
  button.disabled = $("github-radio").disabled = true;
  status.textContent = github ? "Searching GitHub country list..." : "Searching Radio Browser...";
  try {
    matches = await api(github ? "radio/github" : "radio/search", {name, country});
    showMatches();
    status.textContent = matches.length ? "Select a stream to review its URL." : "No matching streams. Try a shorter name or another directory.";
  } catch (e) { status.textContent = e.message; }
  finally { button.disabled = $("github-radio").disabled = false; }
};
for (const id of ["search-name", "search-country"]) {
  $(id).onkeydown = event => {
    if (event.key === "Enter") { event.preventDefault(); $("search-radio").onclick(); }
  };
}
function renderStations(stations) {
  savedUrls = new Set(stations.map(station => station.url));
  showMatches();
  const list = $("radio-favorites"); list.replaceChildren();
  if (!stations.length) list.textContent = "No shared favorites yet.";
  for (const station of stations) {
    const row = document.createElement("div"); row.className = "ligne";
    const play = stationButton("▶ " + station.name, () => playStation(station.url, station.name));
    const edit = stationButton("Edit", () => stationForm(station));
    const remove = stationButton("Delete", () => {
      if (confirm("Delete “" + station.name + "” for everyone on this gateway?")) {
        loadStations("delete", { id: station.id, revision: station.revision });
      }
    });
    row.append(play, edit, remove); list.append(row);
  }
}
async function loadStations(action, data) {
  if (stationBusy) return;
  stationBusy = true;
  const status = $("station-status");
  status.textContent = action ? "Saving…" : "Loading…";
  const controls = ["save-station", "refresh-stations", "cancel-station", "url", "station-name"];
  controls.forEach(id => $(id).disabled = true);
  try {
    const stations = await api(action ? "favorites/" + action : "favorites", data);
    if (!Array.isArray(stations)) throw new Error("Cannot read shared favorites");
    renderStations(stations);
    if (action && (action !== "delete" || editing?.id === data.id)) stationForm();
    status.textContent = action === "delete" ? "Favorite deleted." : action ? "Favorite saved." : "";
  } catch (e) {
    status.textContent = e.message;
  } finally {
    controls.forEach(id => $(id).disabled = false);
    stationBusy = false;
  }
}
$("refresh-stations").onclick = () => loadStations();
$("cancel-station").onclick = () => stationForm();
$("play-station").onclick = () => playStation($("url").value.trim(), $("station-name").value.trim());
$("url-form").onsubmit = e => e.preventDefault();
$("save-station").onclick = () => {
  if (stationBusy) return;
  const url = $("url").value.trim();
  if (!validStream(url)) { bulle("Enter a valid stream URL"); return; }
  const name = $("station-name").value.trim() || new URL(url).hostname;
  if (editing) return loadStations("edit", { id: editing.id, revision: editing.revision, name, url });
  return loadStations("add", { name, url });
};

$("scan").onclick = async () => {
  const b = $("scan"); b.classList.add("tourne");
  try {
    (await api("scan", {})).forEach(update);
    const n = speakers.size;
    bulle(n ? `${n} speaker${n > 1 ? "s" : ""} found` : "No speaker found");
  } catch (e) { bulle("Refresh failed"); }
  finally { b.classList.remove("tourne"); }
};

document.addEventListener("keydown", (e) => { // raccourcis clavier sur ordinateur
  if (e.target !== document.body) return;
  if (e.key === "ArrowUp") { e.preventDefault(); cmd("volume_up"); }
  else if (e.key === "ArrowDown") { e.preventDefault(); cmd("volume_down"); }
  else if (e.key === " ") { e.preventDefault(); $("playpause").click(); }
});

/* ================================================================== démarrage */
initFonds();
api("info").then(info => { $("gateway-version").textContent = "v" + info.version; })
  .catch(() => { $("gateway-version").textContent = "version unavailable"; });
(async () => {
  try { meta = await api("meta"); } catch (e) { /* le flux temps réel réessaiera */ }
  try { (await api("speakers")).forEach(update); } catch (e) { /* */ }
  render();
  connecter();
  pollRelay();
  setInterval(() => { if (!document.hidden) pollRelay(); }, 3000);
})();
