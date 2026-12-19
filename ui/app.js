// Terrace — the touch face for the 7-inch player.
// Sample shelves and sample speakers stand in until this is on the house network.
// Sound goes to a Google Cast speaker, or to this browser's default audio device.
// Bluetooth uses a headset already connected to this phone or computer.

const outputs = [
  { id: "local", kind: "local", name: "This device" },
  { id: "bluetooth", kind: "bluetooth", name: "Bluetooth" },
  { id: "terrace", kind: "cast", name: "Terrace speaker" },
  { id: "kitchen", kind: "cast", name: "Kitchen speaker" },
];

const albums = [
  {
    id: "orchard",
    title: "Night Orchard",
    artist: "Mara Voss",
    style: "wash",
    colors: ["#e2a05a", "#1f6f68", "#14221f"],
    tracks: [
      ["Gate", 182],
      ["Low Sun", 214],
      ["The Long Evening Above the Orchard Wall", 251],
      ["Wind in the Netting", 196],
    ],
  },
  {
    id: "copper",
    title: "Low Sun",
    artist: "The Copper Hour",
    style: "band",
    colors: ["#d4784a", "#f0d2a8", "#1a120e"],
    tracks: [
      ["Kettle On", 168],
      ["Two Chairs", 203],
      ["After the Heat", 237],
    ],
  },
  {
    id: "glass",
    title: "Glasshouse",
    artist: "North Station",
    style: "wash",
    colors: ["#9eb8c8", "#e7d7bf", "#1a2428"],
    tracks: [
      ["Condensation", 154],
      ["Bench", 221],
      ["Closing Time", 188],
    ],
  },
  {
    id: "cedar",
    title: "Salt and Cedar",
    artist: "Field Recording Club",
    style: "band",
    colors: ["#c6b15a", "#6e8f62", "#1a1c12"],
    tracks: [
      ["Porch", 176],
      ["Cicadas", 243],
      ["Late Glass", 201],
    ],
  },
  {
    id: "lane",
    title: "Quiet Rooms",
    artist: "Juniper Lane",
    style: "wash",
    colors: ["#d9a3a0", "#6a4a55", "#1c1416"],
    tracks: [
      ["Left the Door", 192],
      ["Soft Shoes", 164],
      ["Upstairs", 228],
    ],
  },
  {
    id: "notes",
    title: "Terrace Notes",
    artist: "Lena Ortiz",
    style: "wash",
    colors: ["#efe6d4", "#7d9a78", "#243028"],
    tracks: [
      ["First Pour", 149],
      ["Shade", 207],
      ["Stay a Minute", 233],
    ],
  },
];

const playlists = [
  { id: "evening", title: "Evening", picks: [["orchard", 2], ["notes", 1], ["lane", 2], ["copper", 1]] },
  { id: "cooking", title: "Cooking", picks: [["copper", 0], ["glass", 1], ["cedar", 0], ["notes", 0]] },
  { id: "quiet", title: "Quiet", picks: [["lane", 1], ["glass", 0], ["cedar", 2], ["orchard", 3]] },
];

const navStack = [];

const state = {
  route: "home",
  albumId: null,
  playlistId: null,
  query: "",
  scrubbing: false,
  sheet: false,
  outputId: "terrace",
  service: false,
  linked: false,
  account: null,
  serverName: null,
  libraryName: null,
  castError: null,
  playError: null,
  auth: null,
  plexAlbums: null,
  liveOutputs: null,
  remotePlayback: false,
  serverQueue: false,
  libraryGroup: "all",
  libraryFilter: null,
  searchHits: null,
  queue: null,
  queueIndex: 0,
  upcoming: [],
  upNext: false,
  advancing: false,
  locked: false,
  pinGate: null,
  player: { albumId: null, track: 0, position: 0, playing: false, volume: 0.35, ratingKey: "" },
  playback: { mode: "blacklist", pinSet: false, count: 0, keys: [] },
  playPin: null,
  unwanted: null,
  qrImage: "",
};

const PIN_MINUTES_DEFAULT = 15;
const PIN_MINUTES = [5, 15, 30, 60];
let lastActivity = Date.now();

function readStore(key) {
  try { return localStorage.getItem(key); } catch (err) { return null; }
}

function writeStore(key, value) {
  try {
    if (value == null) localStorage.removeItem(key);
    else localStorage.setItem(key, value);
  } catch (err) { /* private mode */ }
}

function pinDigest(pin) {
  let h1 = 0x811c9dc5;
  let h2 = 0x85ebca6b;
  const text = `terrace:${pin}`;
  for (let i = 0; i < text.length; i++) {
    h1 ^= text.charCodeAt(i);
    h1 = Math.imul(h1, 0x01000193);
    h2 ^= text.charCodeAt(i) + i;
    h2 = Math.imul(h2, 0x27d4eb2d);
  }
  return `${(h1 >>> 0).toString(16)}-${(h2 >>> 0).toString(16)}`;
}

function storedPin() {
  return readStore("terrace-pin");
}

function pinMinutes() {
  const n = Number(readStore("terrace-pin-minutes"));
  return PIN_MINUTES.includes(n) ? n : PIN_MINUTES_DEFAULT;
}

function savePin(pin) {
  writeStore("terrace-pin", pinDigest(pin));
  if (!PIN_MINUTES.includes(Number(readStore("terrace-pin-minutes")))) {
    writeStore("terrace-pin-minutes", String(PIN_MINUTES_DEFAULT));
  }
}

function clearPin() {
  writeStore("terrace-pin", null);
  writeStore("terrace-pin-minutes", null);
}

function noteActivity() {
  if (state.locked) return;
  lastActivity = Date.now();
}

function checkIdle(now) {
  if (!storedPin() || state.locked) return;
  const at = now == null ? Date.now() : now;
  if (at - lastActivity >= pinMinutes() * 60 * 1000) lock();
}

function openPin(purpose) {
  const step = purpose === "create" ? "enter" : "current";
  state.pinGate = { purpose, step, digits: "", draft: "", error: "" };
  if (purpose === "unlock") {
    state.locked = true;
    state.sheet = false;
  }
  render();
}

function lock() {
  openPin("unlock");
}

function pinTitle() {
  const gate = state.pinGate;
  if (!gate) return "";
  if (gate.purpose === "unlock") return "Enter PIN";
  if (gate.purpose === "remove") return "Enter your PIN";
  if (gate.step === "again") return "Enter it again";
  if (gate.step === "fresh") return "Choose a new PIN";
  if (gate.purpose === "change") return "Enter your PIN";
  return "Choose a PIN";
}

function finishPin() {
  const gate = state.pinGate;
  const pin = gate.digits;
  const wrong = () => {
    gate.digits = "";
    gate.error = "Wrong PIN";
    render();
  };
  if (gate.purpose === "unlock") {
    if (pinDigest(pin) !== storedPin()) { wrong(); return; }
    state.locked = false;
    state.pinGate = null;
    noteActivity();
    render();
    return;
  }
  if ((gate.purpose === "change" || gate.purpose === "remove") && gate.step === "current") {
    if (pinDigest(pin) !== storedPin()) { wrong(); return; }
    if (gate.purpose === "remove") {
      clearPin();
      state.locked = false;
      state.pinGate = null;
      render();
      return;
    }
    gate.step = "fresh";
    gate.digits = "";
    gate.error = "";
    render();
    return;
  }
  if (gate.step === "enter" || gate.step === "fresh") {
    gate.draft = pin;
    gate.step = "again";
    gate.digits = "";
    gate.error = "";
    render();
    return;
  }
  if (pin !== gate.draft) {
    gate.step = gate.purpose === "change" ? "fresh" : "enter";
    gate.draft = "";
    gate.digits = "";
    gate.error = "Those didn't match. Start again.";
    render();
    return;
  }
  savePin(pin);
  state.locked = false;
  state.pinGate = null;
  noteActivity();
  render();
}

function pressPin(key) {
  const gate = state.pinGate;
  if (!gate) return;
  if (key === "back") {
    gate.digits = gate.digits.slice(0, -1);
    gate.error = "";
    render();
    return;
  }
  if (gate.digits.length >= 4) return;
  gate.digits += key;
  gate.error = "";
  if (gate.digits.length === 4) finishPin();
  else render();
}

function setPinMinutes(mins) {
  if (!PIN_MINUTES.includes(mins)) return;
  writeStore("terrace-pin-minutes", String(mins));
  noteActivity();
  render();
}

const $ = (id) => document.getElementById(id);

function alphaKey(value) {
  return String(value || "")
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, " ")
    .trim();
}

function compareAlpha(a, b) {
  const title = alphaKey(a.title).localeCompare(alphaKey(b.title), undefined, { numeric: true });
  if (title) return title;
  const artist = alphaKey(a.artist).localeCompare(alphaKey(b.artist), undefined, { numeric: true });
  if (artist) return artist;
  return (a.year || 0) - (b.year || 0);
}

function shelfAlbums() {
  return [...(state.plexAlbums || albums)].sort(compareAlpha);
}

function shelfPlaylists() {
  return state.plexAlbums ? [] : playlists;
}

function outputList() {
  return state.liveOutputs || outputs;
}

function albumById(id) {
  if (id === "shuffle" && state.queue) {
    return {
      id: "shuffle",
      title: "Shuffle",
      artist: "Library",
      lazy: false,
      photo: false,
      tracks: state.queue,
    };
  }
  return shelfAlbums().find((album) => album.id === id);
}

function selectedOutput() {
  return outputList().find((output) => output.id === state.outputId)
    || { id: "", kind: "cast", name: state.service ? "Choose speaker" : "Terrace speaker" };
}

function localKind(kind) {
  return kind === "local" || kind === "bluetooth";
}

function outputReady() {
  const output = selectedOutput();
  return Boolean(state.outputId) && (output.kind === "cast" || localKind(output.kind));
}

function outputNote(output) {
  if (output.kind === "bluetooth") return "Headset or speaker already connected to this phone or computer.";
  if (output.kind === "local") return "Default speakers or headphones on this phone or computer.";
  if (output.kind === "cast") return "Google Cast";
  return "";
}

const SILENT_WAV = "data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEARKwAAIhYAQACABAAZGF0YQAAAAA=";
const roomAudio = new Audio();
roomAudio.preload = "auto";
let roomKey = "";
let roomHandoff = "";
let roomGeneration = -1;
let roomProgressAt = 0;

function streamPath(ratingKey) {
  return `/api/stream/${encodeURIComponent(ratingKey)}`;
}

function sameStream(ratingKey) {
  return Boolean(roomAudio.src && roomAudio.src.indexOf(streamPath(ratingKey)) !== -1);
}

function listenerId() {
  try {
    let id = sessionStorage.getItem("terrace-listener");
    if (!id) {
      id = `${Date.now().toString(16)}${Math.random().toString(16).slice(2)}`;
      sessionStorage.setItem("terrace-listener", id);
    }
    return id;
  } catch (err) {
    return "this-page";
  }
}

function stopRoomAudio() {
  roomAudio.pause();
  roomKey = "";
  roomHandoff = "";
  roomGeneration = -1;
  roomAudio.removeAttribute("src");
  roomAudio.load();
}

function unlockRoomAudio() {
  if (!localKind(selectedOutput().kind)) return;
  if (!roomAudio.src) roomAudio.src = SILENT_WAV;
  const pending = roomAudio.play();
  if (pending && pending.catch) pending.catch(() => {});
}

async function routeRoomOutput(output) {
  if (!output || typeof roomAudio.setSinkId !== "function") return;
  const testing = new URLSearchParams(location.search).get("test") === "1";
  if (!testing && output.kind === "bluetooth" && navigator.mediaDevices && navigator.mediaDevices.selectAudioOutput) {
    try {
      const device = await navigator.mediaDevices.selectAudioOutput();
      await roomAudio.setSinkId(device.deviceId);
      return;
    } catch (err) {
      /* The system default is used when the picker is cancelled. */
    }
  }
  try {
    await roomAudio.setSinkId("");
  } catch (err) {
    /* Older browsers play on the default device without a sink id. */
  }
}

function roomOwns(player) {
  return Boolean(player && player.local && player.output === state.outputId && (!player.listener || player.listener === listenerId()));
}

function neighborTrackKey(dir) {
  const cur = current();
  if (!cur) return "";
  let tracks = [];
  let index = 0;
  if (state.queue && state.player.albumId === "shuffle") {
    tracks = state.queue;
    index = state.queueIndex;
  } else if (cur.album && cur.album.tracks) {
    tracks = cur.album.tracks;
    index = cur.index;
  } else {
    return "";
  }
  const step = dir < 0 ? -1 : 1;
  for (let i = index + step; i >= 0 && i < tracks.length; i += step) {
    const row = tracks[i];
    if (!row || !row[2] || songBlocked(row[2])) continue;
    return String(row[2]);
  }
  return "";
}

function primeRoomTrack(ratingKey) {
  // play() has to run in the tap, before any fetch. iOS drops it after an await.
  if (!localKind(selectedOutput().kind) || !ratingKey) return;
  const key = String(ratingKey);
  const continuing = Boolean(roomKey && roomKey !== key);
  if (sameStream(key) && !roomAudio.paused) {
    roomHandoff = continuing ? key : "";
    return;
  }
  if (continuing) roomHandoff = key;
  else {
    roomKey = key;
    roomHandoff = "";
  }
  roomAudio.src = streamPath(key);
  roomAudio.volume = Math.max(0, Math.min(1, state.player.volume || 0.35));
  const pending = roomAudio.play();
  if (pending && pending.catch) {
    pending.catch(() => {
      state.playError = "Tap play so this device can make sound.";
    });
  }
}

function startRoomTrack(player) {
  if (!player || !player.stream) return;
  const key = String(player.ratingKey || "");
  const same = Boolean(player.stream && roomAudio.src && roomAudio.src.indexOf(player.stream) !== -1);
  roomKey = key;
  roomHandoff = "";
  roomGeneration = player.generation || 0;
  roomAudio.volume = Math.max(0, Math.min(1, state.player.volume || 0.35));
  if (same) {
    if (roomAudio.paused && player.playing !== false) {
      const pending = roomAudio.play();
      if (pending && pending.catch) pending.catch(() => {});
    }
    return;
  }
  roomAudio.src = player.stream;
  const pending = roomAudio.play();
  if (pending && pending.catch) {
    pending.catch(() => {
      state.playError = "Tap play so this device can make sound.";
    });
  }
}

function syncRoomAudio(player) {
  if (!roomOwns(player)) {
    if (roomHandoff && player && String(player.ratingKey || "") === roomKey && player.output === state.outputId) return;
    if (roomKey) stopRoomAudio();
    return;
  }
  const key = String(player.ratingKey || "");
  if (roomHandoff && key !== roomHandoff && key === roomKey) return;
  if (key !== roomKey || roomHandoff) {
    startRoomTrack(player);
    return;
  }
  if ((player.generation || 0) !== roomGeneration) {
    roomGeneration = player.generation || 0;
    try {
      roomAudio.currentTime = player.position || 0;
    } catch (err) {
      /* The browser rejects a seek before the file has loaded. */
    }
  }
  roomAudio.volume = Math.max(0, Math.min(1, state.player.volume || 0.35));
  if (player.playing && roomAudio.paused) {
    const pending = roomAudio.play();
    if (pending && pending.catch) pending.catch(() => {});
  } else if (!player.playing && !roomAudio.paused) {
    roomAudio.pause();
  }
}

roomAudio.addEventListener("ended", () => {
  if (!roomKey) return;
  const key = roomKey;
  const upcoming = neighborTrackKey(1);
  if (upcoming) primeRoomTrack(upcoming);
  roomProgressAt = Date.now();
  fetch("/api/transport", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ action: "ended", ratingKey: key }),
  }).then((res) => res.json()).then((data) => {
    applyStatus(data);
    render();
  }).catch(() => {});
});

roomAudio.addEventListener("error", () => {
  if (!roomKey) return;
  state.playError = "This device cannot play that song. Try a Cast speaker, or use an MP3.";
  render();
});

roomAudio.addEventListener("timeupdate", () => {
  if (!roomKey || state.scrubbing || roomHandoff) return;
  state.player.position = roomAudio.currentTime || 0;
  const now = Date.now();
  if (now - roomProgressAt < 4000) return;
  roomProgressAt = now;
  fetch("/api/transport", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ action: "progress", position: state.player.position, ratingKey: roomKey }),
  }).catch(() => {});
});

function escapeText(value) {
  return String(value ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

function fmt(seconds) {
  const s = Math.max(0, Math.floor(seconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

function greeting() {
  const h = new Date().getHours();
  if (h < 12) return "Good morning";
  if (h < 17) return "Good afternoon";
  return "Good evening";
}

function icon(name, solid) {
  const paths = {
    back: '<path d="M15 5 L8 12 L15 19"/>',
    play: '<path d="M8 5.5 v13 l11-6.5 z"/>',
    pause: '<path d="M7 5 h3.2 v14 H7 z M13.8 5 H17 v14 h-3.2 z"/>',
    prev: '<path d="M7 6 v12 M18 6 v12 L9 12 z"/>',
    next: '<path d="M17 6 v12 M6 6 v12 L15 12 z"/>',
    home: '<path d="M4 11 L12 4 L20 11 V20 H15 V14 H9 V20 H4 Z"/>',
    library: '<path d="M6 4 h3 v16 H6 z M11 4 h3 v16 h-3 z M16 8 h3 v12 h-3 z"/>',
    search: '<circle cx="11" cy="11" r="6"/><path d="M16 16 l4 4"/>',
    vol: '<path d="M4 10 h3 l5-4 v12 l-5-4 H4 z M16 9 a4 4 0 0 1 0 6"/>',
    settings: '<circle cx="12" cy="12" r="3"/><path d="M12 3.5 v2.2 M12 18.3 v2.2 M3.5 12 h2.2 M18.3 12 h2.2 M6 6 l1.6 1.6 M16.4 16.4 L18 18 M18 6 l-1.6 1.6 M7.6 16.4 L6 18"/>',
    note: '<path d="M9 16.8 a2.3 2.3 0 1 0 2.3 2.3 V 5.2 L18 7 v2.3"/><circle cx="18" cy="16.6" r="2.3"/>',
  };
  return `<svg class="icon${solid ? " solid" : ""}" viewBox="0 0 24 24" aria-hidden="true">${paths[name]}</svg>`;
}

function genericColors(id) {
  let hash = 0;
  const text = String(id || "terrace");
  for (let i = 0; i < text.length; i += 1) hash = (hash * 33 + text.charCodeAt(i)) >>> 0;
  const hue = hash % 360;
  return [`hsl(${hue} 48% 58%)`, `hsl(${(hue + 32) % 360} 36% 34%)`, `hsl(${hue} 24% 11%)`];
}

function artHTML(album, extra) {
  const dot = extra || "";
  const mark = `<span class="art-mark">${icon("note")}</span>`;
  if (album && album.photo) {
    const src = `/api/art/${encodeURIComponent(album.id)}`;
    return `<div class="art photo">${mark}<img alt="" src="${src}" onerror="this.parentElement.classList.remove('photo');this.remove()">${dot}</div>`;
  }
  if (album && album.colors) {
    const [a, b, c] = album.colors;
    const style = album.style || "wash";
    return `<div class="art ${style}" style="--a:${a};--b:${b};--c:${c}">${dot}</div>`;
  }
  const [a, b, c] = genericColors(album && album.id);
  return `<div class="art generic" style="--a:${a};--b:${b};--c:${c}">${mark}${dot}</div>`;
}

function current() {
  const p = state.player;
  if (!p.albumId) return null;
  const album = albumById(p.albumId);
  if (!album || !album.tracks || !album.tracks[p.track]) return null;
  return { album, track: album.tracks[p.track], index: p.track };
}

function go(route, extra, fromBack) {
  if (!fromBack && route !== state.route) {
    navStack.push({
      route: state.route,
      albumId: state.albumId,
      playlistId: state.playlistId,
      libraryGroup: state.libraryGroup,
      libraryFilter: state.libraryFilter,
    });
  }
  state.route = route;
  if (extra) Object.assign(state, extra);
  const hash = route === "album" ? `#album/${state.albumId}`
    : route === "playlist" ? `#playlist/${state.playlistId}`
    : `#${route}`;
  if (location.hash !== hash) history.pushState(null, "", hash);
  render();
}

function goBack() {
  if (state.route === "library" && state.libraryFilter) {
    state.libraryFilter = null;
    render();
    return;
  }
  const prev = navStack.pop();
  if (!prev) {
    go("home", null, true);
    return;
  }
  state.libraryGroup = prev.libraryGroup || "all";
  state.libraryFilter = prev.libraryFilter || null;
  go(prev.route, { albumId: prev.albumId, playlistId: prev.playlistId }, true);
}

function readHash() {
  const raw = location.hash.replace("#", "");
  const [route, id] = raw.split("/");
  if (route === "album" && albumById(id)) {
    state.route = "album";
    state.albumId = id;
  } else if (route === "playlist" && shelfPlaylists().some((playlist) => playlist.id === id)) {
    state.route = "playlist";
    state.playlistId = id;
  } else if (["home", "library", "search", "settings", "now"].includes(route)) {
    state.route = route;
  } else {
    state.route = "home";
  }
}

async function ensureTracks(album) {
  if (!album || (!album.lazy && !album.stale)) return;
  const ids = (album.ids && album.ids.length ? album.ids : [album.id]).join(",");
  const res = await fetch(`/api/album/${encodeURIComponent(album.id)}?ids=${encodeURIComponent(ids)}`);
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || "Could not load songs.");
  album.tracks = data.tracks || [];
  album.lazy = false;
  album.stale = false;
}

function rememberOutput(id) {
  state.outputId = id;
  try { localStorage.setItem("terrace-output", id); } catch (err) { /* private mode */ }
}

async function stopCasting() {
  stopRoomAudio();
  state.player.playing = false;
  state.remotePlayback = false;
  state.serverQueue = false;
  state.playError = null;
  if (state.service) {
    await fetch("/api/transport", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: "stop" }),
    });
  }
  render();
}

async function selectOutput(id) {
  const previous = state.outputId;
  const cur = current();
  const carry = previous !== id && state.remotePlayback && cur && cur.track && cur.track[2];
  rememberOutput(id);
  state.sheet = false;
  state.playError = null;
  const output = selectedOutput();
  if (!localKind(output.kind)) stopRoomAudio();
  render();
  await routeRoomOutput(output);
  if (carry) {
    state.playError = `Moving to ${output.name}…`;
    render();
    await playAlbum(cur.album.id, cur.index);
    return;
  }
  if (previous !== id && state.remotePlayback) {
    await stopCasting();
    return;
  }
  render();
}

function trackTuple(track) {
  return [track.title, track.duration || 0, track.ratingKey || "", track.albumId || "", track.artist || "", track.album || ""];
}

function songKey(track) {
  return `${alphaKey(track[0])}|${alphaKey(track[4] || "")}`;
}

function shuffledSampleTracks() {
  const tracks = [];
  shelfAlbums().forEach((album) => {
    (album.tracks || []).forEach((track) => {
      tracks.push([track[0], track[1], track[2] || "", album.id, album.artist, album.title]);
    });
  });
  for (let i = tracks.length - 1; i > 0; i -= 1) {
    const j = Math.floor(Math.random() * (i + 1));
    const swap = tracks[i];
    tracks[i] = tracks[j];
    tracks[j] = swap;
  }
  return tracks;
}

async function appendShuffle() {
  if (!state.queue) return;
  if (!state.linked) {
    state.queue.push(...shuffledSampleTracks());
    return;
  }
  const res = await fetch("/api/shuffle?size=40");
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || "Shuffle failed.");
  const seen = new Set(state.queue.map((track) => track[2]));
  const songs = new Set(state.queue.map(songKey));
  (data.tracks || []).forEach((track) => {
    const row = trackTuple(track);
    const key = songKey(row);
    if (!track.ratingKey || seen.has(track.ratingKey) || songs.has(key)) return;
    seen.add(track.ratingKey);
    songs.add(key);
    state.queue.push(row);
  });
}

async function startShuffle() {
  state.playError = null;
  if (state.linked && !outputReady()) {
    state.player.playing = false;
    state.playError = "Choose where to play. Tap the name at the top right.";
    state.sheet = true;
    go("now");
    return;
  }
  if (state.linked) {
    state.playError = "Shuffling the library…";
    go("now");
  }
  try {
    if (state.linked) {
      const res = await fetch("/api/shuffle?size=40");
      const data = await res.json();
      if (!res.ok || !(data.tracks || []).length) {
        state.playError = (data && data.error) || "Nothing to shuffle.";
        render();
        return;
      }
      const songs = new Set();
      state.queue = [];
      data.tracks.forEach((track) => {
        const row = trackTuple(track);
        const key = songKey(row);
        if (!row[2] || songs.has(key)) return;
        songs.add(key);
        state.queue.push(row);
      });
    } else {
      state.queue = shuffledSampleTracks();
    }
  } catch (err) {
    state.playError = "Could not shuffle the library.";
    render();
    return;
  }
  state.queueIndex = 0;
  await playQueue(0);
}

async function playQueue(index) {
  if (!state.queue || !state.queue.length) return;
  if (index >= state.queue.length) await appendShuffle();
  if (index >= state.queue.length) index = 0;
  if (index < 0) index = 0;
  state.queueIndex = index;
  if (index >= state.queue.length - 3) appendShuffle().catch(() => {});
  await playAlbum("shuffle", index);
}

async function stopShuffle() {
  const cur = current();
  const ratingKey = cur && cur.track[2];
  const albumId = cur && cur.track[3];
  const title = cur && cur.track[0];
  state.queue = null;
  const album = albumId && albumById(albumId);
  if (album) {
    if (album.lazy && ratingKey) await ensureTracks(album);
    let index = ratingKey
      ? (album.tracks || []).findIndex((track) => String(track[2]) === String(ratingKey))
      : -1;
    if (index < 0 && title) {
      index = (album.tracks || []).findIndex((track) => track[0] === title);
    }
    if (index >= 0) {
      if (state.serverQueue && state.remotePlayback) {
        await playAlbum(albumId, index);
        return;
      }
      state.player.albumId = albumId;
      state.player.track = index;
    }
  }
  render();
}

function castQueueItems(tracks, album) {
  const items = [];
  (tracks || []).forEach((track) => {
    if (!track[2]) return;
    items.push({
      ratingKey: String(track[2]),
      title: track[0] || "",
      artist: track[4] || (album && album.artist) || "",
      albumId: String(track[3] || (album && album.id) || ""),
      duration: track[1] || 0,
    });
  });
  return items;
}

function followServerTrack(data) {
  const player = data && data.player;
  const key = player && player.ratingKey;
  if (!key) return false;
  if (state.queue && state.player.albumId === "shuffle") {
    const index = state.queue.findIndex((track) => String(track[2]) === String(key));
    if (index < 0) return false;
    const moved = state.queueIndex !== index || state.player.track !== index;
    state.queueIndex = index;
    state.player.track = index;
    return moved;
  }
  const albumId = player.albumId && albumById(player.albumId) ? player.albumId : state.player.albumId;
  const album = albumById(albumId);
  if (!album || !album.tracks) return false;
  const index = album.tracks.findIndex((track) => String(track[2]) === String(key));
  if (index < 0) return false;
  const moved = state.player.albumId !== album.id || state.player.track !== index;
  state.player.albumId = album.id;
  state.player.track = index;
  return moved;
}

async function playAlbum(albumId, index) {
  unlockRoomAudio();
  if (albumId !== "shuffle") state.queue = null;
  const album = albumById(albumId);
  if (album && album.lazy) await ensureTracks(album);
  const track = album && album.tracks[index];
  if (track && state.linked && songBlocked(track[2])) {
    state.playError = "That song is set aside. Play all songs to hear it.";
    go("now");
    return;
  }
  state.player.albumId = albumId;
  state.player.track = index;
  state.player.position = 0;
  state.remotePlayback = false;
  if (!track) {
    state.player.playing = false;
    state.player.ratingKey = "";
    state.playError = "That album has no songs.";
    go("now");
    return;
  }
  state.player.ratingKey = track[2] || "";
  if (!(state.linked && track[2])) {
    state.playError = null;
    state.player.playing = true;
    go("now");
    return;
  }
  if (!outputReady()) {
    state.player.playing = false;
    state.playError = "Choose where to play. Tap the name at the top right.";
    state.sheet = true;
    go("now");
    return;
  }
  if (localKind(selectedOutput().kind) && track[2]) primeRoomTrack(String(track[2]));
  state.player.playing = false;
  state.playError = `Starting on ${selectedOutput().name}…`;
  go("now");
  const source = albumId === "shuffle" ? state.queue : album.tracks;
  const items = castQueueItems(source, album);
  const startAt = items.findIndex((item) => item.ratingKey === String(track[2]));
  const start = startAt < 0 ? 0 : startAt;
  const res = await fetch("/api/queue", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      outputId: state.outputId,
      volume: state.player.volume,
      index: start,
      tracks: items,
      listener: listenerId(),
    }),
  });
  const data = await res.json();
  if (!res.ok) {
    state.player.playing = false;
    state.playError = data.error || (data.player && data.player.error) || "Playback did not start.";
    if (res.status !== 403) state.serverQueue = false;
  } else {
    state.player.playing = true;
    state.remotePlayback = true;
    state.serverQueue = true;
    state.playError = null;
    followServerTrack(data);
    if (data.player && data.player.local) startRoomTrack(data.player);
    else stopRoomAudio();
  }
  render();
}

async function toggle() {
  if (!state.player.albumId) return;
  if (localKind(selectedOutput().kind) && roomKey) {
    if (state.player.playing) roomAudio.pause();
    else unlockRoomAudio();
  }
  if (state.remotePlayback) {
    await fetch("/api/transport", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: state.player.playing ? "pause" : "play" }),
    });
  }
  state.player.playing = !state.player.playing;
  render();
}

async function step(dir) {
  const cur = current();
  if (!cur) return;
  if (localKind(selectedOutput().kind)) {
    const key = neighborTrackKey(dir);
    if (key) primeRoomTrack(key);
    else unlockRoomAudio();
  }
  if (state.serverQueue && state.remotePlayback) {
    const res = await fetch("/api/transport", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: dir > 0 ? "next" : "previous" }),
    });
    const data = await res.json();
    applyStatus(data);
    render();
    return;
  }
  if (state.queue && state.player.albumId === "shuffle") {
    await playQueue(state.queueIndex + dir);
    return;
  }
  if (cur.album.lazy) await ensureTracks(cur.album);
  let index = cur.index + dir;
  if (index < 0) index = 0;
  if (index >= cur.album.tracks.length) index = cur.album.tracks.length - 1;
  if (index === cur.index) return;
  playAlbum(cur.album.id, index);
}

function render() {
  const main = $("main");
  const scroll = main ? main.scrollTop : 0;
  try {
    const cur = current();
    const onNow = state.route === "now";
    $("top").innerHTML = headerHTML();
    $("main").innerHTML = viewHTML();
    $("tabs").hidden = onNow;
    $("tabs").innerHTML = tabsHTML();
    $("mini").hidden = onNow || !cur;
    if (cur && !onNow) {
      const artAlbum = albumById(cur.track[3]) || cur.album;
      $("mini").innerHTML = `
        ${nowArtHTML(artAlbum)}
        <span><strong>${escapeText(cur.track[0])}</strong><em>${escapeText(cur.track[4] || cur.album.artist)}</em></span>
        <span class="icon-btn" id="mini-toggle">${icon(state.player.playing ? "pause" : "play", true)}</span>`;
    }
    const sheet = $("sheet");
    sheet.hidden = !state.sheet;
    sheet.innerHTML = state.sheet ? sheetHTML() : "";
    const lock = $("lock");
    if (lock) {
      lock.hidden = !state.pinGate;
      lock.innerHTML = state.pinGate ? lockHTML() : "";
    }
    const playPin = $("play-pin");
    if (playPin) {
      playPin.hidden = !state.playPin;
      playPin.innerHTML = state.playPin ? playPinHTML() : "";
    }
    const upNextSheet = $("upnext-sheet");
    if (upNextSheet) {
      upNextSheet.hidden = !state.upNext;
      upNextSheet.innerHTML = state.upNext ? upNextHTML() : "";
    }
    const unwanted = $("unwanted");
    if (unwanted) {
      unwanted.hidden = !state.unwanted;
      unwanted.innerHTML = state.unwanted ? unwantedHTML() : "";
    }
    paintScrub();
  } catch (err) {
    if (main) main.textContent = err.message;
  }
  bind();
  if (main) main.scrollTop = scroll;
}

function headerHTML() {
  const showBack = state.route !== "home";
  const quiet = showBack;
  let eyebrow = "Terrace";
  let title = greeting();
  if (state.route === "library") title = state.libraryFilter || "Library";
  if (state.route === "search") title = "Search";
  if (state.route === "settings") title = "Settings";
  if (state.route === "album") {
    const album = albumById(state.albumId);
    eyebrow = album ? album.artist : "Album";
    title = "Album";
  }
  if (state.route === "playlist") {
    eyebrow = "Playlist";
    title = shelfPlaylists().find((playlist) => playlist.id === state.playlistId).title;
  }
  if (state.route === "now") {
    eyebrow = state.queue && state.player.albumId === "shuffle" ? "Shuffle" : "Playing";
    title = "Now";
  }
  const output = selectedOutput();
  const kind = outputNote(output) || "Sound";
  $("top").classList.toggle("quiet", quiet);
  return `
    <button class="icon-btn" id="back" type="button" ${showBack ? "" : "hidden"} aria-label="Back">${icon("back")}</button>
    <div><p class="eyebrow">${eyebrow}</p><h1>${title}</h1></div>
    <div class="top-actions">
      <button class="speaker" id="output" type="button" aria-haspopup="dialog" aria-label="Sound output, ${output.name}, ${kind}">
        <i data-kind="${output.kind}"></i><b>${output.name}</b>
      </button>
      ${state.remotePlayback ? `<button class="text-btn stop" type="button">Stop speaker</button>` : ""}
    </div>`;
}

function sheetHTML() {
  const row = (output) => {
    const on = output.id === state.outputId;
    return `<button class="out" type="button" data-output="${output.id}" ${on ? 'aria-current="true"' : ""}>
      <span><strong>${escapeText(output.name)}</strong><em>${escapeText(outputNote(output))}</em></span>
    </button>`;
  };
  const source = outputList();
  const here = source.filter((output) => localKind(output.kind)).map(row).join("");
  const cast = source.filter((output) => output.kind === "cast").map(row).join("");
  const note = state.service
    ? (state.castError || "Cast keeps playing if this screen sleeps. This device and Bluetooth play here.")
    : "These names are samples. Settings explains how to use your own speakers.";
  return `
    <button class="scrim" id="sheet-close" type="button" aria-label="Close"></button>
    <div class="sheet-card" role="dialog" aria-label="Sound">
      <h2>Sound</h2>
      <p class="section-label">This device</p>
      <div class="list">${here}</div>
      <p class="section-label">Google Cast</p>
      <div class="list">${cast || `<p class="sheet-note">No Cast speaker yet.</p>`}</div>
      <p class="sheet-note">${escapeText(note)}</p>
    </div>`;
}

function tabsHTML() {
  const items = [["home", "Home", "home", true], ["library", "Library", "library", true], ["search", "Search", "search", false], ["settings", "Settings", "settings", false]];
  return items.map(([id, label, glyph, solid]) => `
    <button type="button" data-route="${id}" aria-current="${state.route === id ? "page" : "false"}">
      ${icon(glyph, solid)}<span>${label}</span>
    </button>`).join("");
}

function viewHTML() {
  if (state.route === "home") return homeHTML();
  if (state.route === "library") return libraryHTML();
  if (state.route === "search") return searchHTML();
  if (state.route === "settings") return settingsHTML();
  if (state.route === "album") return albumHTML(albumById(state.albumId));
  if (state.route === "playlist") return playlistHTML();
  if (state.route === "now") return nowHTML();
  return "";
}

function settingsHTML() {
  const account = state.linked
    ? `<strong>${escapeText(state.account || "Signed in")}</strong><em>${escapeText(state.serverName || "No server found on this network")}${state.libraryName ? ` · ${escapeText(state.libraryName)}` : ""}</em>`
    : `<strong>Not signed in</strong><em>The shelves below Home are samples until you sign in to Plex.</em>`;
  let action = "";
  if (!state.service) {
    action = `<p class="sheet-note">This window was opened as a file, so sign-in and Cast are off. Use the local player address instead: http://127.0.0.1:8787</p>`;
  } else if (state.auth) {
    action = `<p class="code">${escapeText(state.auth.code)}</p>
      <a class="play-wide link" href="${escapeAttr(state.auth.url)}" target="_blank" rel="noopener">Open Plex sign-in</a>
      <p class="sheet-note">Enter that code, then come back. This page notices when you approve it.</p>
      <button class="text-btn" id="cancel-auth" type="button">Cancel</button>`;
  } else if (state.linked) {
    action = `<button class="text-btn" id="sign-out" type="button">Sign out</button>`;
  } else {
    action = `<button class="play-wide" id="sign-in" type="button">Sign in</button>`;
  }
  const sound = outputList().map((output) => {
    const note = outputNote(output);
    const on = output.id === state.outputId;
    return `<button class="out" type="button" data-output="${output.id}" ${on ? 'aria-current="true"' : ""}>
      <span><strong>${escapeText(output.name)}</strong><em>${note}</em></span>
    </button>`;
  }).join("");
  return `
    <p class="section-label">Plex</p>
    <div class="set">${account}${action}</div>
    <p class="section-label">Sound</p>
    <div class="list">${sound}</div>
    <button class="text-btn" id="rescan" type="button" ${state.service ? "" : "hidden"}>Look for Cast speakers</button>
    <p class="sheet-note">${escapeText(state.castError || (state.service ? "This device uses the default speakers, headphones, or Bluetooth on this phone or computer. A Cast speaker keeps playing if the screen sleeps." : "Sample speaker names are showing."))}</p>
    ${state.linked ? `<p class="section-label">Playback</p><div class="set"><strong>${state.playback.mode === "all" ? "Play all songs" : "Skip unwanted"}</strong><em>${state.playback.count || 0} songs set aside. Cast blends the last 5 seconds. This device starts the next song when one ends.</em></div>` : ""}
    ${lockSettingsHTML()}`;
}

function lockSettingsHTML() {
  if (!storedPin()) {
    return `
      <p class="section-label">Lock</p>
      <div class="set"><strong>PIN off</strong><em>Set a 4-digit PIN. The screen locks after ${PIN_MINUTES_DEFAULT} minutes of no touches.</em></div>
      <button class="play-wide" id="set-pin" type="button">Set a PIN</button>`;
  }
  const minutes = PIN_MINUTES.map((mins) => `
    <button type="button" data-pin-minutes="${mins}" ${pinMinutes() === mins ? 'aria-current="true"' : ""}>${mins}</button>
  `).join("");
  return `
    <p class="section-label">Lock</p>
    <div class="set"><strong>PIN on</strong><em>Locks after ${pinMinutes()} minutes of no touches. Music keeps playing.</em></div>
    <p class="section-label">Lock after</p>
    <div class="segment quad" role="group" aria-label="Lock after">${minutes}</div>
    <div class="pin-actions">
      <button class="text-btn" id="change-pin" type="button">Change PIN</button>
      <button class="text-btn" id="remove-pin" type="button">Remove PIN</button>
    </div>`;
}

function lockHTML() {
  const gate = state.pinGate;
  const dots = [0, 1, 2, 3].map((i) => `<i class="${i < gate.digits.length ? "on" : ""}"></i>`).join("");
  const keys = ["1", "2", "3", "4", "5", "6", "7", "8", "9", "", "0", "back"].map((key) => {
    if (!key) return "<span></span>";
    if (key === "back") return `<button class="ghost" type="button" data-pin="back" aria-label="Delete">Delete</button>`;
    return `<button type="button" data-pin="${key}">${key}</button>`;
  }).join("");
  const cur = current();
  const now = gate.purpose === "unlock" && cur && state.player.playing
    ? `<p class="lock-now"><span>${escapeText(cur.track[0])}</span><em>${escapeText(cur.album.artist)}</em></p>`
    : "";
  const cancel = gate.purpose === "unlock" ? "" : `<button class="text-btn" id="pin-cancel" type="button">Cancel</button>`;
  return `
    <div class="lock-copy">
      <p class="eyebrow">Terrace</p>
      <h2>${pinTitle()}</h2>
      ${now}
      <div class="pin-dots" aria-hidden="true">${dots}</div>
      <p class="pin-msg">${escapeText(gate.error || "")}</p>
      ${cancel}
    </div>
    <div class="pad">${keys}</div>`;
}

function playPinTitle() {
  const gate = state.playPin;
  if (!gate) return "";
  if (gate.purpose === "list") return "Unwanted songs";
  if (gate.purpose === "reset") return "Allow every song";
  if (gate.purpose === "qr" && gate.step === "fresh") return "Choose a PIN";
  if (gate.purpose === "qr" && gate.step === "again") return "Enter it again";
  if (gate.purpose === "qr") return "Show the code";
  if (gate.step === "fresh") return "Choose a PIN";
  if (gate.step === "again") return "Enter it again";
  return "Confirm";
}

function playPinHTML() {
  const gate = state.playPin;
  const keys = ["1", "2", "3", "4", "5", "6", "7", "8", "9", "delete", "0"].map((key) => {
    if (key === "delete") return `<button class="ghost" type="button" data-play-pin="delete" aria-label="Delete">Delete</button>`;
    return `<button type="button" data-play-pin="${key}">${key}</button>`;
  }).join("");
  const dots = [0, 1, 2, 3].map((index) => `<i class="${index < gate.digits.length ? "on" : ""}"></i>`).join("");
  const help = gate.purpose === "qr"
    ? (gate.step === "fresh"
      ? "Pick a 4-digit PIN. It shows the code a phone scans to open the Terrace remote."
      : gate.step === "again"
        ? "Enter the same PIN to confirm."
        : "Enter your PIN to show the code for the Terrace remote.")
    : gate.purpose === "list"
    ? "Enter your PIN to see songs set aside."
    : gate.purpose === "reset"
    ? "Enter your PIN to remove every set-aside tag."
    : gate.step === "fresh"
      ? "Pick a 4-digit PIN. It confirms songs you never want to hear again."
      : gate.step === "again"
        ? "Enter the same PIN to confirm."
        : "Enter your PIN to set this song aside.";
  return `
    <div class="lock-copy">
      <p class="eyebrow">Terrace</p>
      <h2>${playPinTitle()}</h2>
      <p class="sheet-note">${help}</p>
      <div class="pin-dots" aria-hidden="true">${dots}</div>
      <p class="pin-msg">${escapeText(gate.error || "")}</p>
      <button class="text-btn" id="play-pin-cancel" type="button">Cancel</button>
    </div>
    <div class="pad">${keys}</div>`;
}

function openPlayPin(purpose) {
  const key = state.player.ratingKey || (current() && current().track && current().track[2]) || "";
  if (purpose === "block" && !key) return;
  if (purpose === "reset" && !state.playback.count) return;
  if ((purpose === "reset" || purpose === "list") && !state.playback.pinSet) {
    state.playError = "Choose a PIN by setting a song aside first.";
    render();
    return;
  }
  state.playPin = {
    purpose,
    step: (purpose === "block" || purpose === "qr") && !state.playback.pinSet ? "fresh" : "enter",
    digits: "",
    draft: "",
    error: "",
    ratingKey: key,
  };
  render();
}

async function submitPlayPin(pin) {
  const gate = state.playPin;
  if (!gate) return;
  const body = { action: gate.purpose, pin };
  if (gate.purpose === "block") {
    body.ratingKey = gate.ratingKey;
    const cur = current();
    body.title = (cur && cur.track[0]) || "";
    body.artist = (cur && (cur.track[4] || cur.album.artist)) || "";
  }
  const res = await fetch("/api/playback", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = await res.json();
  if (!res.ok) {
    gate.digits = "";
    gate.error = data.error || "That PIN was not accepted.";
    if (data.pinSet) state.playback.pinSet = true;
    render();
    return;
  }
  applyPlayback(data);
  state.playPin = null;
  if (gate.purpose === "list") {
    state.unwanted = { pin, songs: data.songs || [], error: "" };
    state.sheet = false;
    render();
    return;
  }
  if (gate.purpose === "qr") {
    state.qrImage = data.qr || "";
    state.playError = state.qrImage ? "" : "Could not make the code.";
    render();
    return;
  }
  state.playError = gate.purpose === "reset" ? "Every song can play again." : "Set aside. Skip unwanted will leave it out.";
  render();
}

function pressPlayPin(key) {
  const gate = state.playPin;
  if (!gate) return;
  if (key === "delete") {
    gate.digits = gate.digits.slice(0, -1);
    gate.error = "";
    render();
    return;
  }
  if (gate.digits.length >= 4) return;
  gate.digits += key;
  gate.error = "";
  if (gate.digits.length < 4) {
    render();
    return;
  }
  if (gate.step === "fresh") {
    gate.draft = gate.digits;
    gate.digits = "";
    gate.step = "again";
    render();
    return;
  }
  if (gate.step === "again" && gate.digits !== gate.draft) {
    gate.digits = "";
    gate.draft = "";
    gate.step = "fresh";
    gate.error = "Those didn't match. Start again.";
    render();
    return;
  }
  submitPlayPin(gate.digits);
}

async function setPlaybackMode(mode) {
  const res = await fetch("/api/playback", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ action: "mode", mode }),
  });
  const data = await res.json();
  if (!res.ok) {
    state.playError = data.error || "Could not change playback.";
    render();
    return;
  }
  applyPlayback(data);
  state.playError = mode === "all" ? "Playing every song, including ones you set aside." : "Skipping songs you set aside.";
  render();
}

function homeHTML() {
  const cards = shelfAlbums().map((album) => {
    const live = state.player.albumId === album.id && state.player.playing;
    return `<button class="card" type="button" data-album="${album.id}">
      ${artHTML(album, live ? '<i class="playing-dot"></i>' : "")}
      <h3>${escapeText(album.title)}</h3>
      <p>${escapeText(album.artist)}</p>
    </button>`;
  }).join("");
  const lists = shelfPlaylists().map((p) => `
    <button class="row" type="button" data-playlist="${p.id}">
      <span class="meta">${p.picks.length}</span>
      <span><strong>${escapeText(p.title)}</strong><em>Playlist</em></span>
      <span></span>
    </button>`).join("");
  const playlistBlock = lists
    ? `<p class="section-label">Playlists</p><div class="list">${lists}</div>`
    : "";
  return `<button class="play-wide" id="shuffle" type="button">Shuffle library</button><p class="section-label">Albums</p><div class="grid">${cards}</div>${playlistBlock}`;
}

function decadeLabel(year) {
  const value = Number(year);
  if (!value || value < 1900 || value > 2099) return "Unknown";
  return `${Math.floor(value / 10) * 10}s`;
}

function libraryGroups(kind) {
  const groups = new Map();
  shelfAlbums().forEach((album) => {
    const keys = kind === "genre"
      ? (album.genres && album.genres.length ? album.genres : ["Unknown"])
      : [decadeLabel(album.year)];
    keys.forEach((key) => {
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(album);
    });
  });
  const entries = [...groups.entries()];
  if (kind === "decade") {
    entries.sort((a, b) => {
      if (a[0] === "Unknown") return 1;
      if (b[0] === "Unknown") return -1;
      return Number(b[0].slice(0, 4)) - Number(a[0].slice(0, 4));
    });
  } else {
    entries.sort((a, b) => a[0].localeCompare(b[0]));
  }
  return entries;
}

function albumRows(albums) {
  return albums.map((album) => `
    <button class="row" type="button" data-album="${escapeAttr(album.id)}">
      ${artHTML(album)}
      <span><strong>${escapeText(album.title)}</strong><em>${escapeText(album.artist)}${album.year ? ` · ${album.year}` : ""}</em></span>
      <span></span>
    </button>`).join("");
}

function libraryHTML() {
  const modes = [["all", "All"], ["genre", "Genre"], ["decade", "Decade"]];
  const shuffle = `<button class="play-wide" id="shuffle" type="button">Shuffle library</button>`;
  const segment = `${shuffle}<div class="segment">${modes.map(([id, label]) => `
    <button type="button" data-group="${id}" ${state.libraryGroup === id ? 'aria-current="true"' : ""}>${label}</button>
  `).join("")}</div>`;
  if (state.libraryGroup === "all") {
    const all = shelfAlbums();
    return `${segment}<div class="list">${albumRows(all) || `<p class="empty">Nothing in the library yet.</p>`}</div>`;
  }
  if (!state.libraryFilter) {
    const groups = libraryGroups(state.libraryGroup);
    if (!groups.length) return `${segment}<p class="empty">Nothing in the library yet.</p>`;
    return `${segment}<div class="list">${groups.map(([name, albums]) => `
      <button class="row" type="button" data-library-filter="${escapeAttr(name)}">
        <span class="meta">${albums.length}</span>
        <span><strong>${escapeText(name)}</strong><em>${albums.length === 1 ? "1 album" : `${albums.length} albums`}</em></span>
        <span></span>
      </button>`).join("")}</div>`;
  }
  const match = libraryGroups(state.libraryGroup).find(([name]) => name === state.libraryFilter);
  const albums = match ? match[1] : [];
  return `${segment}<div class="list">${albumRows(albums) || `<p class="empty">No albums in this group.</p>`}</div>`;
}

function searchHTML() {
  return `<input class="search" id="q" placeholder="Albums, artists, songs" value="${escapeAttr(state.query)}" autocomplete="off">
    <div id="results">${resultsHTML()}</div>`;
}

function resultsHTML() {
  const q = state.query.trim().toLowerCase();
  if (!q) return `<p class="empty">Try an album, an artist, or a song.</p>`;
  if (state.searchHits) {
    const albumRows = state.searchHits.albums.map((album) => `
      <button class="row" type="button" data-album="${escapeAttr(album.id)}">
        ${artHTML(album)}
        <span><strong>${escapeText(album.title)}</strong><em>${escapeText(album.artist)}</em></span>
        <span></span>
      </button>`).join("");
    const trackRows = state.searchHits.tracks.map((track) => `
      <button class="track" type="button" data-found="${escapeAttr(track.albumId)}:${escapeAttr(track.ratingKey)}:${track.duration}">
        <span></span><strong>${escapeText(track.title)}</strong><span>${fmt(track.duration)}</span>
      </button>`).join("");
    if (!albumRows && !trackRows) return `<p class="empty">Nothing in your library matches.</p>`;
    return `${albumRows ? `<div class="list">${albumRows}</div>` : ""}${trackRows}`;
  }
  const foundAlbums = shelfAlbums().filter((album) =>
    album.title.toLowerCase().includes(q) || album.artist.toLowerCase().includes(q));
  const foundTracks = [];
  shelfAlbums().forEach((album) => {
    album.tracks.forEach((track, index) => {
      if (track[0].toLowerCase().includes(q)) foundTracks.push({ album, index, track });
    });
  });
  if (!foundAlbums.length && !foundTracks.length) return `<p class="empty">Nothing in the sample shelves matches.</p>`;
  const albumRows = foundAlbums.map((album) => `
    <button class="row" type="button" data-album="${album.id}">
      ${artHTML(album)}
      <span><strong>${escapeText(album.title)}</strong><em>${escapeText(album.artist)}</em></span>
      <span></span>
    </button>`).join("");
  const trackRows = foundTracks.map(({ album, index, track }) => `
    <button class="track" type="button" data-play="${album.id}:${index}">
      <span>${index + 1}</span><strong>${escapeText(track[0])}</strong><span>${fmt(track[1])}</span>
    </button>`).join("");
  return `${albumRows ? `<div class="list">${albumRows}</div>` : ""}${trackRows}`;
}

function albumHTML(album) {
  if (!album) return `<p class="empty">That album is not on this shelf.</p>`;
  const songs = album.lazy
    ? `<p class="sheet-note">Loading songs…</p>`
    : `<div class="list">${trackButtons(album)}</div>`;
  return `<div class="album-head">
      ${artHTML(album)}
      <div>
        <h2>${escapeText(album.title)}</h2>
        <p class="meta">${escapeText(album.artist)}</p>
        <button class="play-wide" type="button" id="play-album">Play</button>
      </div>
    </div>
    ${songs}`;
}

function playlistHTML() {
  const list = shelfPlaylists().find((playlist) => playlist.id === state.playlistId);
  const rows = list.picks.map(([albumId, index]) => {
    const album = albumById(albumId);
    const track = album.tracks[index];
    return `<button class="row" type="button" data-play="${albumId}:${index}">
      ${artHTML(album)}
      <span><strong>${track[0]}</strong><em>${album.artist}</em></span>
      <span>${fmt(track[1])}</span>
    </button>`;
  }).join("");
  return `<button class="play-wide" type="button" id="play-list">Play</button><div class="list">${rows}</div>`;
}

function trackButtons(album) {
  return album.tracks.map((track, index) => {
    const current = state.player.albumId === album.id && state.player.track === index;
    return `<button class="track${current ? " current" : ""}" type="button" data-play="${album.id}:${index}">
      <span>${index + 1}</span><strong>${escapeText(track[0])}</strong><span>${fmt(track[1])}</span>
    </button>`;
  }).join("");
}

function songBlocked(ratingKey) {
  if (state.playback.mode !== "blacklist" || !ratingKey) return false;
  return state.playback.keys.indexOf(String(ratingKey)) !== -1;
}

function playbackControlsHTML() {
  const mode = state.playback.mode === "all" ? "all" : "blacklist";
  const count = state.playback.count || 0;
  const cur = current();
  const key = state.player.ratingKey || (cur && cur.track && cur.track[2]) || "";
  return `
    <div class="segment pair" role="group" aria-label="Playback">
      <button type="button" id="mode-skip" ${mode === "blacklist" ? 'aria-current="true"' : ""}>Skip unwanted</button>
      <button type="button" id="mode-all" ${mode === "all" ? 'aria-current="true"' : ""}>Play all songs</button>
    </div>
    <p class="sheet-note">Cast blends the last 5 seconds. This device starts the next song when one ends. ${count ? `${count} songs are set aside.` : "No songs are set aside."}</p>
    <button class="text-btn" id="block-song" type="button" ${key ? "" : "hidden"}>Don't play this song again</button>
    <button class="text-btn" id="show-unwanted" type="button">Unwanted songs${count ? ` (${count})` : ""}</button>
    <button class="text-btn" id="clear-blocked" type="button" ${count ? "" : "hidden"}>Allow every song again</button>`;
}

function unwantedHTML() {
  const sheet = state.unwanted;
  if (!sheet) return "";
  const rows = (sheet.songs || []).map((song) => `
    <label class="unwanted-row">
      <input type="checkbox" checked data-release="${escapeAttr(String(song.ratingKey || ""))}">
      <span><strong>${escapeText(song.title || "Untitled")}</strong><em>${escapeText(song.artist || "")}</em></span>
    </label>`).join("");
  return `
    <button class="scrim" id="unwanted-close" type="button" aria-label="Close"></button>
    <div class="sheet-card" role="dialog" aria-label="Unwanted songs">
      <h2>Unwanted songs</h2>
      <p class="sheet-note">Uncheck a song to let it play again.</p>
      <div class="list">${rows || `<p class="sheet-note">No songs are set aside.</p>`}</div>
      ${sheet.error ? `<p class="sheet-note">${escapeText(sheet.error)}</p>` : ""}
      <button class="text-btn" id="unwanted-done" type="button">Close</button>
    </div>`;
}

async function releaseSong(ratingKey) {
  const sheet = state.unwanted;
  if (!sheet) return;
  const res = await fetch("/api/playback", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ action: "release", pin: sheet.pin, ratingKey }),
  });
  const data = await res.json();
  if (!res.ok) {
    sheet.error = data.error || "Could not restore that song.";
    render();
    return;
  }
  applyPlayback(data);
  sheet.songs = data.songs || [];
  sheet.error = "";
  state.playError = "That song can play again.";
  render();
}

function nowArtHTML(album) {
  const fallback = `<img class="home-mark" src="data:image/png;base64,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" alt="homeMuzik">`;
  if (album && album.photo) {
    const src = `/api/art/${encodeURIComponent(album.id)}`;
    return `<div class="art photo">${fallback}<img alt="" src="${src}" onerror="this.remove()"></div>`;
  }
  if (album && album.colors) return artHTML(album);
  return `<div class="art">${fallback}</div>`;
}

function qrSlotHTML() {
  if (!state.service) return "";
  if (state.qrImage) {
    return `<img class="qr-code" alt="Open the Terrace remote on a phone" src="${escapeAttr(state.qrImage)}">`;
  }
  return `<button class="qr-btn" id="show-qr" type="button">QR</button>`;
}

function upcomingSongs() {
  if (state.serverQueue) return state.upcoming || [];
  if (state.queue && state.player.albumId === "shuffle") {
    return state.queue.slice((state.queueIndex || 0) + 1).map((row) => ({
      title: row[0] || "Untitled",
      artist: row[4] || "",
    }));
  }
  const cur = current();
  if (!cur || !cur.album || !cur.album.tracks) return [];
  return cur.album.tracks.slice(cur.index + 1).map((row) => ({
    title: row[0] || "Untitled",
    artist: row[4] || cur.album.artist || "",
  }));
}

function upNextHTML() {
  const songs = upcomingSongs();
  const rows = songs.map((song, index) => `
    <p class="out">
      <strong>${escapeText(`${index + 1}. ${song.title || "Untitled"}`)}</strong>
      ${song.artist ? `<em>${escapeText(song.artist)}</em>` : ""}
    </p>`).join("");
  return `
    <button class="scrim" id="upnext-close" type="button" aria-label="Close"></button>
    <div class="sheet-card" role="dialog" aria-label="Up next">
      <h2>Up next</h2>
      <div class="list">${rows || `<p class="sheet-note">Nothing is coming up.</p>`}</div>
    </div>`;
}

function nowHTML() {
  const cur = current();
  if (!cur) {
    const qr = qrSlotHTML();
    if (!qr) return `<p class="empty">Choose something from the shelves.</p>`;
    return `<div class="now-title"><p class="empty">Choose something from the shelves.</p>${qr}</div>`;
  }
  const [title, duration] = cur.track;
  const artAlbum = albumById(cur.track[3]) || cur.album;
  const who = cur.track[4] ? `${cur.track[4]} · ${cur.track[5] || ""}` : `${cur.album.artist} · ${cur.album.title}`;
  const shuffling = state.queue && state.player.albumId === "shuffle";
  return `<div class="now">
    ${nowArtHTML(artAlbum)}
    <div class="now-side">
      <div class="now-title">
        <div class="now-names">
          <h2>${escapeText(title)}</h2>
          <p class="who">${escapeText(who)}</p>
          ${state.playError ? `<p class="sheet-note">${escapeText(state.playError)}</p>` : ""}
        </div>
        ${qrSlotHTML()}
      </div>
      <div>
        <div class="times"><span id="pos">${fmt(state.player.position)}</span><span id="dur">${fmt(duration)}</span></div>
        <input id="scrub" type="range" min="0" max="${duration}" step="1" value="${Math.floor(state.player.position)}" aria-label="Position">
      </div>
      <div class="transport">
        <span class="transport-side">
          <button class="shuffle-toggle${shuffling ? " on" : ""}" type="button" id="shuffle-now" aria-pressed="${shuffling ? "true" : "false"}">Shuffle</button>
          <button class="icon-btn" type="button" id="prev" aria-label="Previous">${icon("prev", true)}</button>
        </span>
        <button class="play" type="button" id="toggle" aria-label="${state.player.playing ? "Pause" : "Play"}">${icon(state.player.playing ? "pause" : "play", true)}</button>
        <span class="transport-side transport-next">
          <button class="icon-btn" type="button" id="next" aria-label="Next">${icon("next", true)}</button>
          <button class="upnext" type="button" id="upnext">UpNext</button>
        </span>
      </div>
      <label class="vol">${icon("vol")}<input id="vol" type="range" min="0" max="1" step="0.01" value="${state.player.volume}" aria-label="Volume"><span id="vol-label">${Math.round(state.player.volume * 100)}</span></label>
      ${state.linked ? playbackControlsHTML() : ""}
    </div>
  </div>`;
}

function escapeAttr(value) {
  return value.replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;");
}

function bind() {
  const back = $("back");
  if (back) back.onclick = () => goBack();
  document.querySelectorAll("[data-route]").forEach((el) => {
    el.onclick = () => go(el.dataset.route);
  });
  document.querySelectorAll("[data-album]").forEach((el) => {
    el.onclick = async () => {
      const album = albumById(el.dataset.album);
      go("album", { albumId: el.dataset.album });
      if (album && (album.lazy || album.stale)) {
        if (album.lazy) {
          const main = $("main");
          if (main) main.insertAdjacentHTML("beforeend", `<p class="sheet-note" id="loading">Loading songs…</p>`);
        }
        try {
          await ensureTracks(album);
        } catch (err) {
          state.playError = "Could not load songs from Plex.";
        }
        if (state.route === "album" && state.albumId === album.id) render();
      }
    };
  });
  document.querySelectorAll("[data-playlist]").forEach((el) => {
    el.onclick = () => go("playlist", { playlistId: el.dataset.playlist });
  });
  document.querySelectorAll("[data-play]").forEach((el) => {
    el.onclick = () => {
      const [albumId, index] = el.dataset.play.split(":");
      playAlbum(albumId, Number(index));
    };
  });
  document.querySelectorAll("[data-found]").forEach((el) => {
    el.onclick = async () => {
      const [albumId, ratingKey, duration] = el.dataset.found.split(":");
      const title = el.querySelector("strong").textContent;
      let album = albumById(albumId);
      if (!album) {
        album = { id: albumId, title: "", artist: "", photo: true, lazy: true, tracks: [] };
        state.plexAlbums = state.plexAlbums || [];
        state.plexAlbums.push(album);
      }
      if (album.lazy) await ensureTracks(album);
      let index = album.tracks.findIndex((track) => String(track[2]) === String(ratingKey));
      if (index < 0) {
        album.tracks.push([title, Number(duration), ratingKey]);
        index = album.tracks.length - 1;
      }
      playAlbum(albumId, index);
    };
  });
  const playAlbumBtn = $("play-album");
  if (playAlbumBtn) playAlbumBtn.onclick = () => playAlbum(state.albumId, 0);
  const playListBtn = $("play-list");
  if (playListBtn) {
    playListBtn.onclick = () => {
      const list = shelfPlaylists().find((playlist) => playlist.id === state.playlistId);
      playAlbum(list.picks[0][0], list.picks[0][1]);
    };
  }
  const mini = $("mini");
  if (mini && !mini.hidden) {
    mini.onclick = (event) => {
      if (event.target.closest("#mini-toggle")) {
        event.stopPropagation();
        toggle();
        return;
      }
      go("now");
    };
  }
  const toggleBtn = $("toggle");
  if (toggleBtn) toggleBtn.onclick = toggle;
  const prev = $("prev");
  if (prev) prev.onclick = () => step(-1);
  const next = $("next");
  if (next) next.onclick = () => step(1);
  const upNextBtn = $("upnext");
  if (upNextBtn) upNextBtn.onclick = () => {
    state.sheet = false;
    state.upNext = true;
    render();
  };
  const upNextClose = $("upnext-close");
  if (upNextClose) upNextClose.onclick = () => {
    state.upNext = false;
    render();
  };
  const shuffle = $("shuffle");
  if (shuffle) shuffle.onclick = () => startShuffle();
  const shuffleNow = $("shuffle-now");
  if (shuffleNow) shuffleNow.onclick = () => (state.queue && state.player.albumId === "shuffle" ? stopShuffle() : startShuffle());
  const scrub = $("scrub");
  if (scrub) {
    const sendSeek = () => {
      const position = Number(scrub.value);
      state.player.position = position;
      if (!state.remotePlayback) {
        state.scrubbing = false;
        paintScrub();
        return;
      }
      if (roomKey) {
        try { roomAudio.currentTime = position; } catch (err) { /* not loaded yet */ }
      }
      fetch("/api/transport", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: "seek", position }),
      }).finally(() => {
        state.scrubbing = false;
        paintScrub();
      });
    };
    scrub.onpointerdown = () => { state.scrubbing = true; };
    scrub.oninput = () => {
      state.scrubbing = true;
      state.player.position = Number(scrub.value);
      paintScrub();
    };
    scrub.onchange = sendSeek;
    scrub.onpointerup = sendSeek;
  }
  const vol = $("vol");
  if (vol) {
    vol.oninput = () => {
      state.player.volume = Number(vol.value);
      if (roomKey) roomAudio.volume = Math.max(0, Math.min(1, state.player.volume));
      const label = $("vol-label");
      if (label) label.textContent = String(Math.round(state.player.volume * 100));
      paintScrub();
    };
    vol.onchange = () => {
      if (!state.remotePlayback) return;
      fetch("/api/transport", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: "volume", value: state.player.volume }),
      });
    };
  }
  const outputBtn = $("output");
  if (outputBtn) outputBtn.onclick = () => { state.sheet = true; state.upNext = false; render(); };
  const closeSheet = $("sheet-close");
  if (closeSheet) closeSheet.onclick = () => { state.sheet = false; render(); };
  document.querySelectorAll("[data-output]").forEach((el) => {
    el.onclick = () => selectOutput(el.dataset.output);
  });
  document.querySelectorAll("[data-group]").forEach((el) => {
    el.onclick = () => {
      state.libraryGroup = el.dataset.group;
      state.libraryFilter = null;
      render();
    };
  });
  document.querySelectorAll("[data-library-filter]").forEach((el) => {
    el.onclick = () => {
      state.libraryFilter = el.dataset.libraryFilter;
      render();
    };
  });
  document.querySelectorAll(".stop").forEach((el) => {
    el.onclick = () => stopCasting();
  });
  const q = $("q");
  if (q) {
    q.oninput = async () => {
      state.query = q.value;
      state.searchHits = null;
      if (state.linked && state.query.trim()) {
        const res = await fetch(`/api/search?q=${encodeURIComponent(state.query.trim())}`);
        state.searchHits = await res.json();
      }
      const results = $("results");
      if (!results) return;
      results.innerHTML = resultsHTML();
      bind();
    };
  }
  const signIn = $("sign-in");
  if (signIn) signIn.onclick = startSignIn;
  const signOut = $("sign-out");
  if (signOut) signOut.onclick = signOutOfPlex;
  const cancelAuth = $("cancel-auth");
  if (cancelAuth) cancelAuth.onclick = () => { state.auth = null; render(); };
  const rescan = $("rescan");
  if (rescan) rescan.onclick = scanCast;
  const setPinBtn = $("set-pin");
  if (setPinBtn) setPinBtn.onclick = () => openPin("create");
  const changePinBtn = $("change-pin");
  if (changePinBtn) changePinBtn.onclick = () => openPin("change");
  const removePinBtn = $("remove-pin");
  if (removePinBtn) removePinBtn.onclick = () => openPin("remove");
  document.querySelectorAll("[data-pin]").forEach((el) => {
    el.onclick = () => pressPin(el.dataset.pin);
  });
  document.querySelectorAll("[data-pin-minutes]").forEach((el) => {
    el.onclick = () => setPinMinutes(Number(el.dataset.pinMinutes));
  });
  const pinCancel = $("pin-cancel");
  if (pinCancel) pinCancel.onclick = () => { state.pinGate = null; render(); };
  const modeSkip = $("mode-skip");
  if (modeSkip) modeSkip.onclick = () => setPlaybackMode("blacklist");
  const modeAll = $("mode-all");
  if (modeAll) modeAll.onclick = () => setPlaybackMode("all");
  const blockSong = $("block-song");
  if (blockSong) blockSong.onclick = () => openPlayPin("block");
  const showUnwanted = $("show-unwanted");
  if (showUnwanted) showUnwanted.onclick = () => openPlayPin("list");
  const clearBlocked = $("clear-blocked");
  if (clearBlocked) clearBlocked.onclick = () => openPlayPin("reset");
  const showQr = $("show-qr");
  if (showQr) showQr.onclick = () => openPlayPin("qr");
  document.querySelectorAll("[data-release]").forEach((el) => {
    el.onchange = () => {
      if (el.checked) return;
      releaseSong(el.getAttribute("data-release"));
    };
  });
  const unwantedClose = $("unwanted-close");
  if (unwantedClose) unwantedClose.onclick = () => { state.unwanted = null; render(); };
  const unwantedDone = $("unwanted-done");
  if (unwantedDone) unwantedDone.onclick = () => { state.unwanted = null; render(); };
  document.querySelectorAll("[data-play-pin]").forEach((el) => {
    el.onclick = () => pressPlayPin(el.dataset.playPin);
  });
  const playPinCancel = $("play-pin-cancel");
  if (playPinCancel) playPinCancel.onclick = () => { state.playPin = null; render(); };
}

function paintScrub() {
  const scrub = $("scrub");
  const cur = current();
  if (scrub && cur) {
    const pct = (state.player.position / cur.track[1]) * 100;
    scrub.style.setProperty("--track", `linear-gradient(90deg, var(--accent) ${pct}%, rgba(244,240,231,0.18) ${pct}%)`);
    const pos = $("pos");
    if (pos) pos.textContent = fmt(state.player.position);
    if (!state.scrubbing) scrub.value = String(Math.floor(state.player.position));
  }
  const vol = $("vol");
  if (vol) {
    const pct = state.player.volume * 100;
    vol.style.setProperty("--track", `linear-gradient(90deg, var(--ink) ${pct}%, rgba(244,240,231,0.18) ${pct}%)`);
  }
}

function tick() {
  const p = state.player;
  const cur = current();
  if (state.remotePlayback || !cur || !p.playing || state.scrubbing) return;
  p.position += 0.25;
  if (p.position >= cur.track[1]) {
    if (state.queue && p.albumId === "shuffle") {
      if (state.advancing) return;
      state.advancing = true;
      p.playing = false;
      playQueue(state.queueIndex + 1).finally(() => { state.advancing = false; });
      return;
    }
    if (p.track < cur.album.tracks.length - 1) {
      p.track += 1;
      p.position = 0;
      render();
      return;
    }
    p.position = cur.track[1];
    p.playing = false;
    render();
    return;
  }
  paintScrub();
}

function typePin(pin) {
  for (const digit of String(pin)) document.querySelector(`[data-pin="${digit}"]`).click();
}

function selfTest() {
  const errors = [];
  const check = (cond, msg) => { if (!cond) errors.push(msg); };
  clearPin();
  state.locked = false;
  state.pinGate = null;
  render();
  go("library");
  check($("main").textContent.includes("Genre"), "library grouping missing");
  document.querySelector('[data-group="decade"]').click();
  check(state.libraryGroup === "decade", "decade was not selected");
  check($("main").textContent.includes("Unknown"), "decades missing");
  document.querySelector('[data-group="all"]').click();
  go("settings");
  check($("main").textContent.includes("Plex"), "settings missing plex");
  check($("main").textContent.includes("Sign in") || $("main").textContent.includes("Not signed in"), "settings missing sign in");
  check($("main").textContent.includes("Sound"), "settings missing sound");
  go("home");
  check(selectedOutput().kind === "cast", "default output is not Cast");
  $("output").click();
  check(!$("sheet").hidden, "sound sheet did not open");
  check($("sheet").textContent.includes("This device"), "this device option missing");
  check($("sheet").textContent.includes("Bluetooth"), "bluetooth option missing");
  document.querySelector('[data-output="bluetooth"]').click();
  check(state.outputId === "bluetooth", "bluetooth was not selected");
  check($("sheet").hidden, "sound sheet stayed open");
  $("output").click();
  document.querySelector('[data-output="local"]').click();
  check(state.outputId === "local", "this device was not selected");
  check($("sheet").hidden, "sound sheet stayed open after this device");
  $("output").click();
  document.querySelector('[data-output="terrace"]').click();
  check(selectedOutput().kind === "cast", "could not return to Cast");
  check($("main").textContent.includes("Night Orchard"), "home missing album");
  check(document.querySelectorAll(".card").length === albums.length, "album count");
  check(document.querySelector(".card h3").textContent === "Glasshouse", "library is not alphabetical");
  const generic = document.createElement("div");
  generic.innerHTML = artHTML({ id: "no-art", title: "No Art", artist: "A" });
  check(generic.querySelector(".art.generic .art-mark"), "missing generic cover");
  state.playback = { mode: "blacklist", pinSet: true, count: 1, keys: ["nope"] };
  check(playbackControlsHTML().includes("Unwanted songs"), "unwanted list button");
  check(songBlocked("nope") && !songBlocked("ok"), "blacklist filter");
  state.playback.mode = "all";
  check(!songBlocked("nope"), "play all allows tagged songs");
  state.playback = { mode: "blacklist", pinSet: false, count: 0, keys: [] };
  const orchard = albums.find((album) => album.id === "orchard");
  const savedTrack = orchard.tracks[2];
  orchard.tracks[2] = [savedTrack[0], savedTrack[1], "wall"];
  state.player.albumId = "orchard";
  state.player.track = 0;
  state.queue = null;
  state.serverQueue = false;
  check(followServerTrack({ player: { ratingKey: "wall", albumId: "orchard" } }) && state.player.track === 2, "server queue follow");
  orchard.tracks[2] = savedTrack;
  state.player.albumId = null;
  state.player.track = 0;
  const bareNow = document.createElement("div");
  bareNow.innerHTML = nowArtHTML({ id: "bare", title: "Bare", artist: "A" });
  check(bareNow.querySelector("img.home-mark[alt='homeMuzik']") && !bareNow.querySelector(".art.photo"), "now playing missing cover");
  const coveredNow = document.createElement("div");
  coveredNow.innerHTML = nowArtHTML({ id: "pic", photo: true, title: "Pic" });
  check(coveredNow.querySelector("img.home-mark") && coveredNow.querySelector('img[src="/api/art/pic"]'), "now playing keeps cover");
  go("album", { albumId: "orchard" });
  check($("main").textContent.includes("Orchard Wall"), "long title missing");
  $("play-album").click();
  check(state.route === "now", "play did not open now");
  check($("main").textContent.includes("Gate"), "first track");
  check($("upnext") && $("upnext").textContent === "UpNext", "up next button");
  state.serverQueue = true;
  state.upcoming = [{ title: "Later Song", artist: "Later Artist" }];
  $("upnext").click();
  check(state.upNext && $("upnext-sheet") && !$("upnext-sheet").hidden, "up next did not open");
  check($("upnext-sheet").textContent.includes("Later Song"), "up next missing song");
  check($("upnext-sheet").textContent.includes("Later Artist"), "up next missing artist");
  $("upnext-close").click();
  check(!state.upNext && $("upnext-sheet").hidden, "up next did not close");
  state.serverQueue = false;
  state.upcoming = [];
  check(state.player.playing, "not playing");
  state.player.position = 181.8;
  tick();
  check(state.player.track === 1, "did not advance");
  check($("main").textContent.includes("Low Sun"), "second track title");
  go("library");
  check($("shuffle") && $("shuffle").textContent.includes("Shuffle library"), "library shuffle missing");
  go("home");
  check($("shuffle"), "shuffle missing");
  $("shuffle").click();
  check(state.queue && state.queue.length > 5, "shuffle queue short");
  check(state.player.albumId === "shuffle" && state.route === "now", "shuffle did not start");
  check($("shuffle-now") && $("shuffle-now").getAttribute("aria-pressed") === "true", "shuffle toggle off");
  check(document.querySelector(".now .who").textContent.includes("·"), "shuffle missing album");
  const shuffledTitle = document.querySelector(".now h2").textContent;
  const firstKey = state.queue[0][2] + state.queue[0][0];
  $("next").click();
  check(state.queueIndex === 1, "shuffle next did not move");
  check(state.queue[1][2] + state.queue[1][0] !== firstKey, "shuffle next repeated");
  check(document.querySelector(".now h2").textContent !== shuffledTitle, "shuffle next title");
  $("prev").click();
  check(state.queueIndex === 0 && document.querySelector(".now h2").textContent === shuffledTitle, "shuffle previous failed");
  $("next").click();
  $("shuffle-now").click();
  check(!state.queue, "shuffle did not turn off");
  check($("shuffle-now") && $("shuffle-now").getAttribute("aria-pressed") === "false", "shuffle stayed on");
  state.player.albumId = "orchard";
  state.player.track = 1;
  state.player.position = 0;
  state.player.playing = true;
  render();
  $("next").click();
  check(!state.queue && state.player.albumId === "orchard" && state.player.track === 2, "album next stayed in shuffle");
  $("toggle").click();
  check(!state.player.playing, "pause failed");
  go("search");
  $("q").value = "cicada";
  $("q").dispatchEvent(new Event("input"));
  check($("results").textContent.includes("Cicadas"), "search miss");
  $("q").value = "zzzz";
  $("q").dispatchEvent(new Event("input"));
  check($("results").textContent.includes("Nothing"), "empty search");
  const main = $("main");
  state.player.track = 2;
  state.player.position = 12;
  state.player.playing = true;
  go("now");
  const title = document.querySelector(".now h2");
  check(title && title.textContent.includes("Orchard Wall"), "long title missing on now");
  check(main.scrollHeight <= main.clientHeight + 2, `now overflows ${main.scrollHeight} > ${main.clientHeight}`);
  check(title.scrollWidth <= title.clientWidth + 2, "title wider than the screen");
  check(!document.querySelector("#show-qr"), "sample mode hides the phone code");
  state.service = true;
  render();
  check(!!$("show-qr") && !$("main").querySelector(".qr-code"), "phone code button missing");
  state.service = false;
  state.qrImage = "";
  render();
  const transport = document.querySelector(".transport");
  check(transport && transport.scrollWidth <= transport.clientWidth + 2, `transport overflows ${transport && transport.scrollWidth} > ${transport && transport.clientWidth}`);
  go("settings");
  check($("main").textContent.includes("PIN off"), "pin setting missing");
  check($("main").textContent.includes("15 minutes"), "default pin timeout missing");
  $("set-pin").click();
  check(!$("lock").hidden && pinTitle() === "Choose a PIN", "pin pad did not open");
  typePin("1234");
  check(pinTitle() === "Enter it again", "pin confirm missing");
  typePin("9999");
  check(state.pinGate && state.pinGate.error.includes("didn't match"), "pin mismatch not caught");
  typePin("1234");
  typePin("1234");
  check(storedPin() === pinDigest("1234"), "pin was not saved");
  check(!state.locked && !state.pinGate, "pin setup stayed open");
  check($("main").textContent.includes("Locks after 15 minutes"), "saved pin did not use 15 minutes");
  const lockEl = $("lock");
  lastActivity = Date.now() - 14 * 60 * 1000;
  checkIdle(Date.now());
  check(!state.locked, "locked before 15 minutes");
  lastActivity = Date.now() - 15 * 60 * 1000 - 1000;
  checkIdle(Date.now());
  check(state.locked && pinTitle() === "Enter PIN", "did not lock at 15 minutes");
  check(lockEl.scrollHeight <= lockEl.clientHeight + 2, `pin screen overflows ${lockEl.scrollHeight} > ${lockEl.clientHeight}`);
  const nowLine = lockEl.querySelector(".lock-now span");
  if (nowLine) check(nowLine.scrollWidth <= nowLine.clientWidth + 2, `pin title overflows ${nowLine.scrollWidth} > ${nowLine.clientWidth}`);
  typePin("0000");
  check(state.locked && state.pinGate.error === "Wrong PIN", "wrong pin was accepted");
  typePin("1234");
  check(!state.locked, "right pin did not unlock");
  document.querySelector('[data-pin-minutes="30"]').click();
  check(pinMinutes() === 30, "timeout was not changed");
  lastActivity = Date.now() - 16 * 60 * 1000;
  checkIdle(Date.now());
  check(!state.locked, "30 minute timeout locked early");
  lastActivity = Date.now() - 30 * 60 * 1000 - 1000;
  checkIdle(Date.now());
  check(state.locked, "30 minute timeout did not lock");
  typePin("1234");
  $("remove-pin").click();
  typePin("1234");
  check(!storedPin() && $("main").textContent.includes("PIN off"), "pin was not removed");
  clearPin();
  state.locked = false;
  state.pinGate = null;
  if (window.innerWidth > window.innerHeight) {
    const device = $("device");
    check(Math.abs(device.clientWidth - window.innerWidth) <= 2, `landscape width ${device.clientWidth} != ${window.innerWidth}`);
    check(Math.abs(device.clientHeight - window.innerHeight) <= 2, `landscape height ${device.clientHeight} != ${window.innerHeight}`);
    go("home");
    const cols = getComputedStyle(document.querySelector(".grid")).gridTemplateColumns.split(" ").filter(Boolean).length;
    check(cols >= 3, `landscape album columns ${cols}`);
    go("now");
    check($("main").scrollHeight <= $("main").clientHeight + 2, `landscape now overflows ${$("main").scrollHeight} > ${$("main").clientHeight}`);
  }
  const shot = new URLSearchParams(location.search).get("shot");
  if (shot === "lock" || shot === "settings" || shot === "now" || shot === "home") {
    savePin("1234");
    state.locked = false;
    state.pinGate = null;
    if (shot === "lock") lock();
    else if (shot === "now") go("now");
    else if (shot === "home") go("home");
    else go("settings");
    document.title = errors.length ? `FAIL ${errors.join("; ")}` : shot.toUpperCase();
    return;
  }
  const report = errors.length ? `FAIL ${errors.join("; ")}` : "PASS";
  document.title = report;
  console.log(report);
}

window.addEventListener("popstate", () => { readHash(); render(); });

async function applyStatus(data) {
  state.linked = Boolean(data.linked);
  state.account = data.account || null;
  state.serverName = data.server || null;
  state.libraryName = data.library || null;
  state.castError = data.castError || null;
  if (data.outputs && data.outputs.length) {
    state.liveOutputs = data.outputs;
    if (!data.outputs.some((output) => output.id === state.outputId)) state.outputId = "";
  }
  if (data.queue && data.queue.active) state.serverQueue = true;
  if (data.queue) state.upcoming = data.queue.active ? (data.queue.upcoming || []) : [];
  if (data.player && state.remotePlayback && !state.scrubbing) {
    const here = roomOwns(data.player);
    state.player.playing = data.player.playing;
    if (!here) state.player.position = data.player.position || 0;
    if (data.player.ratingKey) state.player.ratingKey = data.player.ratingKey;
    if (state.serverQueue) followServerTrack(data);
    syncRoomAudio(data.player);
  } else if (data.player) {
    syncRoomAudio(data.player);
  }
  applyPlayback(data);
}

function applyPlayback(data) {
  if (!data || !data.playback) return false;
  const prevMode = state.playback.mode;
  const prevCount = state.playback.count;
  state.playback.mode = data.playback.mode === "all" ? "all" : "blacklist";
  state.playback.pinSet = Boolean(data.playback.pinSet);
  state.playback.count = data.playback.blocked || 0;
  state.playback.keys = data.playback.keys || [];
  return prevMode !== state.playback.mode || prevCount !== state.playback.count;
}

let libraryStamp = "";
let libraryBusy = false;

function applyAlbums(albums, updated) {
  const previous = new Map((state.plexAlbums || []).map((album) => [album.id, album]));
  const next = (albums || []).map((album) => {
    const old = previous.get(album.id);
    if (old && !old.lazy) {
      album.tracks = old.tracks;
      album.lazy = false;
      album.stale = true;
    }
    return album;
  });
  const before = state.plexAlbums || [];
  const same = before.length === next.length && before.every((album, index) => (
    album.id === next[index].id && album.title === next[index].title && album.photo === next[index].photo
  ));
  state.plexAlbums = next;
  if (updated) libraryStamp = updated;
  const open = next.find((album) => album.id === state.albumId && album.stale);
  const typing = document.activeElement && document.activeElement.matches("input, textarea");
  if (open) ensureTracks(open).then(() => { if (!typing) render(); });
  if (!same && !typing) render();
}

async function refreshLibrary() {
  if (!state.linked || location.protocol === "file:" || libraryBusy) return;
  libraryBusy = true;
  try {
    const stampRes = await fetch("/api/library/stamp");
    if (!stampRes.ok) return;
    const stampBody = await stampRes.json();
    const stamp = stampBody.updated || "";
    if (stamp && stamp === libraryStamp) return;
    const res = await fetch("/api/library");
    if (!res.ok) return;
    const body = await res.json();
    applyAlbums(body.albums || [], body.updated || stamp);
  } catch (err) {
    /* Keep the shelf that is already on screen if Plex blips. */
  } finally {
    libraryBusy = false;
  }
}

async function connectService() {
  if (location.protocol === "file:") {
    state.service = false;
    return;
  }
  try {
    const res = await fetch("/api/status");
    if (!res.ok) throw new Error("status");
    const data = await res.json();
    state.service = true;
    applyStatus(data);
    if (data.linked) {
      const lib = await fetch("/api/library");
      const body = await lib.json();
      libraryStamp = body.updated || "";
      state.plexAlbums = body.albums || [];
    } else {
      state.plexAlbums = null;
      libraryStamp = "";
    }
  } catch (err) {
    state.service = false;
  }
  render();
}

async function startSignIn() {
  const res = await fetch("/api/auth/start", { method: "POST" });
  const data = await res.json();
  if (!res.ok) {
    state.playError = data.error || "Could not start sign-in.";
    render();
    return;
  }
  state.auth = data;
  render();
  pollAuth();
}

async function pollAuth() {
  if (!state.auth) return;
  const res = await fetch("/api/auth/poll");
  const data = await res.json();
  if (data.linked) {
    state.auth = null;
    await connectService();
    go("home");
    return;
  }
  setTimeout(pollAuth, 2000);
}

async function signOutOfPlex() {
  await fetch("/api/auth/out", { method: "POST" });
  state.linked = false;
  state.plexAlbums = null;
  state.account = null;
  state.remotePlayback = false;
  state.serverQueue = false;
  await connectService();
}

async function scanCast() {
  state.castError = "Looking for Cast speakers…";
  render();
  const res = await fetch("/api/cast/scan", { method: "POST" });
  applyStatus(await res.json());
  render();
}

async function pollPlayer() {
  if (!state.remotePlayback || state.scrubbing || location.protocol === "file:") return;
  try {
    const wasPlaying = state.player.playing;
    const prevPos = state.player.position;
    const beforeKey = state.player.ratingKey;
    const beforeTrack = state.player.track;
    const dur = (current() && current().track[1]) || 0;
    const res = await fetch("/api/status");
    const data = await res.json();
    applyStatus(data);
    const end = (data.player && data.player.duration) || dur;
    const finished = !state.serverQueue && state.queue && state.player.albumId === "shuffle" && wasPlaying
      && data.player && data.player.state === "IDLE" && end > 4 && prevPos >= end - 4;
    if (finished && !state.advancing) {
      state.advancing = true;
      playQueue(state.queueIndex + 1).finally(() => { state.advancing = false; });
      return;
    }
    const songChanged = state.player.ratingKey !== beforeKey || state.player.track !== beforeTrack;
    if (songChanged && !state.scrubbing && !state.playPin && !state.unwanted && !state.sheet && !state.pinGate && !state.locked) {
      render();
      return;
    }
    paintScrub();
    const toggleBtn = $("toggle");
    if (toggleBtn && state.route === "now") {
      toggleBtn.innerHTML = icon(state.player.playing ? "pause" : "play", true);
    }
  } catch (err) {
    /* The page keeps the last position if the service blips. */
  }
}

readHash();
if (storedPin()) lock();
render();
setInterval(tick, 250);
setInterval(pollPlayer, 1000);
setInterval(checkIdle, 5000);
setInterval(refreshLibrary, 30000);
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible") refreshLibrary();
});
["pointerdown", "keydown"].forEach((type) => {
  document.addEventListener(type, () => noteActivity(), true);
});

if (new URLSearchParams(location.search).has("test")) selfTest();
else connectService();
