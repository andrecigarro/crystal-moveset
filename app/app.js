/* Crystal Movesets — offline PWA. Move numbers come from bundled PokéAPI data. */
"use strict";

const STORAGE_KEY = "crystal-moveset-party-v1";
const DATA_URL = "./data/crystal.json";

const UTILITY_KEYS = new Set([
  "thunder-wave", "toxic", "stun-spore", "sleep-powder", "spore", "hypnosis",
  "lovely-kiss", "sing", "confuse-ray", "glare", "rest", "sleep-talk",
  "recover", "soft-boiled", "milk-drink", "morning-sun", "synthesis", "moonlight",
  "reflect", "light-screen", "protect", "detect", "swords-dance", "agility",
  "curse", "belly-drum", "spikes", "mean-look", "spider-web", "heal-bell",
  "aromatherapy", "baton-pass", "encore", "leech-seed", "will-o-wisp",
]);

const LEVEL_DAMAGE = new Set(["night-shade", "seismic-toss", "psywave"]);

let DATA = null;
let MOVES = null;
let SPECIES = [];
let SPECIES_BY_ID = new Map();
let view = "party";
let detailId = null;
let party = loadParty();

function loadParty() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    return raw ? JSON.parse(raw) : [];
  } catch {
    return [];
  }
}

function saveParty() {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(party));
}

function $(id) { return document.getElementById(id); }

function moveOf(id) {
  return MOVES[String(id)];
}

function fmtStat(v, kind) {
  if (v == null) {
    if (kind === "accuracy") return "— (never misses or no check)";
    if (kind === "power") return "—";
    return "—";
  }
  return String(v);
}

function typeChip(typeKey, name) {
  const label = name || (typeKey === "unknown" ? "???" : typeKey);
  return `<span class="chip" data-type="${typeKey}">${esc(label)}</span>`;
}

function esc(s) {
  return String(s ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function availableMoves(species, level) {
  const items = [];
  const seen = new Map();

  function add(moveId, source, extra) {
    const move = moveOf(moveId);
    if (!move) return;
    const prev = seen.get(moveId);
    const rec = { move, source, ...extra };
    if (!prev) {
      seen.set(moveId, rec);
      items.push(rec);
    } else if (source === "level-up" && prev.source !== "level-up") {
      // Prefer showing that it is also (or primarily) a level-up move.
      prev.source = "level-up";
      prev.level = extra.level;
      if (extra.also) prev.also = extra.also.concat(prev.also || []);
    } else if (prev.source === "level-up") {
      prev.also = prev.also || [];
      prev.also.push({ source, ...extra });
    }
  }

  for (const e of species.learnset.levelUp) {
    if (e.level <= level) add(e.move, "level-up", { level: e.level });
  }
  for (const e of species.learnset.machine) {
    const mac = DATA.machines[e.machine] || { code: e.machine, kind: e.kind, availability: "one-time" };
    add(e.move, mac.kind === "HM" ? "hm" : "tm", { machine: e.machine, machineInfo: mac });
  }
  for (const e of species.learnset.tutor) {
    add(e.move, "tutor", {});
  }
  return items;
}

function laterLevelUps(species, level) {
  return species.learnset.levelUp
    .filter((e) => e.level > level)
    .map((e) => ({ move: moveOf(e.move), level: e.level, source: "level-up-later" }))
    .filter((e) => e.move);
}

function isStab(species, move) {
  return move.category !== "status" && species.types.includes(move.type);
}

function expectedPower(move) {
  if (move.variablePower) return 40; // modest placeholder; real Gen II power is DV-based
  if (LEVEL_DAMAGE.has(move.key)) return 50;
  if (move.power == null) return 0;
  const acc = move.accuracy == null ? 100 : move.accuracy;
  return move.power * (acc / 100);
}

function coverageScore(species, move, chart) {
  if (move.category === "status" || !move.type) return 0;
  const stabTypes = species.types;
  let bonus = 0;
  const targets = Object.keys(chart[move.type] || {});
  for (const t of targets) {
    const mul = chart[move.type][t] || 100;
    const stabBest = Math.max(
      ...stabTypes.map((st) => (chart[st] && chart[st][t]) || 100)
    );
    if (mul >= 200 && stabBest < 200) bonus += 2;
    if (mul >= 200 && stabBest <= 50) bonus += 2;
  }
  return bonus;
}

function recommend(species, level) {
  const chart = DATA.typeChart;
  const pool = availableMoves(species, level);
  const atk = species.baseStats.atk || 0;
  const spa = species.baseStats.spa || 0;
  const prefersSpecial = spa >= atk;

  function score(item) {
    const m = item.move;
    let s = 0;
    const reasons = [];
    if (m.category === "status") {
      if (UTILITY_KEYS.has(m.key)) {
        s = 55;
        reasons.push("utility / status or recovery");
      } else {
        s = 20;
      }
    } else {
      let p = expectedPower(m);
      if (isStab(species, m)) {
        p *= 1.5;
        reasons.push("STAB");
      }
      // In Gen II, category follows type. Prefer the side this species attacks with.
      if (m.category === "special" && prefersSpecial) p *= 1.08;
      if (m.category === "physical" && !prefersSpecial) p *= 1.08;
      const cov = coverageScore(species, m, chart);
      if (cov) reasons.push("coverage");
      s = p + cov * 8;
      if (item.source === "level-up") s += 3;
      if (item.source === "hm" && !isStab(species, m) && p < 80) {
        s -= 15;
        reasons.push("HM (consider an HM slave)");
      } else if (item.source === "hm") {
        reasons.push("HM — reusable, but it occupies a moveslot");
      }
      if (item.source === "tutor") reasons.push("Crystal tutor (4000 coins, post-Hall of Fame)");
      if (m.variablePower) reasons.push("Hidden Power's type and power depend on DVs");
    }
    if (item.source === "tm" && item.machineInfo && item.machineInfo.availability === "buyable") {
      reasons.push(`buyable ${item.machine}`);
    }
    return { ...item, score: s, reasons };
  }

  const ranked = pool.map(score).sort((a, b) => b.score - a.score);
  const picked = [];
  const usedTypes = new Set();

  function take(pred, force) {
    for (const item of ranked) {
      if (picked.find((p) => p.move.id === item.move.id)) continue;
      if (!pred(item)) continue;
      if (!force && item.move.category !== "status" && usedTypes.has(item.move.type) && picked.length < 3) {
        continue;
      }
      picked.push(item);
      if (item.move.category !== "status") usedTypes.add(item.move.type);
      return item;
    }
    return null;
  }

  // 1) Best STAB damaging move
  take((i) => i.move.category !== "status" && isStab(species, i.move), true);
  // 2) Coverage: damaging, different type, preferably not redundant
  take((i) => i.move.category !== "status" && !isStab(species, i.move));
  // 3) Utility, or second STAB if dual-type / leftover
  const util = take((i) => i.move.category === "status" && UTILITY_KEYS.has(i.move.key));
  if (!util) take((i) => i.move.category !== "status");
  // 4) Best remaining, allowing same type if needed
  take(() => true, true);

  const summary = [];
  if (picked.some((p) => isStab(species, p.move))) summary.push("Keeps a STAB attack.");
  if (picked.some((p) => p.move.category !== "status" && !isStab(species, p.move))) {
    summary.push("Adds a coverage type so you are not stuck on one attacking type.");
  }
  if (picked.some((p) => p.move.category === "status")) summary.push("Includes a utility or status move for the playthrough.");
  if (picked.some((p) => p.source === "hm")) {
    summary.push("An HM is in the set — if you only need the field effect, teach it to an HM slave instead.");
  }

  return { picked, summary, ranked };
}

/* ---------- views ---------- */

function setView(name, opts = {}) {
  view = name;
  if (opts.detailId != null) detailId = opts.detailId;
  $("view-party").classList.toggle("hidden", name !== "party");
  $("view-add").classList.toggle("hidden", name !== "add");
  $("view-detail").classList.toggle("hidden", name !== "detail");
  $("backBtn").classList.toggle("hidden", name !== "detail");
  $("tabbar").classList.toggle("hidden", name === "detail");
  document.querySelectorAll(".tab").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.view === name);
  });
  if (name === "party") {
    $("screenTitle").textContent = "Party";
    $("screenSub").textContent = DATA.gameName;
    renderParty();
  } else if (name === "add") {
    $("screenTitle").textContent = "Add Pokémon";
    $("screenSub").textContent = "Search the Crystal dex";
    renderAdd();
  } else {
    const entry = party.find((p) => p.id === detailId);
    const sp = entry && SPECIES_BY_ID.get(entry.speciesId);
    $("screenTitle").textContent = entry && sp ? (entry.nickname || sp.name) : "Pokémon";
    $("screenSub").textContent = entry ? `Lv. ${entry.level} · ${DATA.gameName}` : "";
    renderDetail();
  }
}

function renderParty() {
  const el = $("view-party");
  if (!party.length) {
    el.innerHTML = `<div class="empty">No Pokémon yet. Add one from the Add tab, set its level, and review the moves it can learn in Crystal.</div>`;
    return;
  }
  el.innerHTML = party.map((p) => {
    const sp = SPECIES_BY_ID.get(p.speciesId);
    if (!sp) return "";
    const selected = (p.selectedMoves || []).map((id) => moveOf(id)).filter(Boolean);
    const movesLine = selected.length
      ? selected.map((m) => m.name).join(" · ")
      : "No moves picked yet";
    return `<article class="card">
      <div class="party-head">
        <div>
          <strong>${esc(p.nickname || sp.name)}</strong>
          <div class="muted">Lv. ${p.level}</div>
        </div>
        <div class="types">${sp.types.map((t) => typeChip(t)).join("")}</div>
      </div>
      <p class="why">${esc(movesLine)}</p>
      <div style="display:flex;gap:8px;margin-top:10px">
        <button class="primary grow" data-open="${p.id}">Moveset</button>
        <button class="remove" data-remove="${p.id}">Remove</button>
      </div>
    </article>`;
  }).join("");
  el.querySelectorAll("[data-open]").forEach((b) => b.addEventListener("click", () => setView("detail", { detailId: b.dataset.open })));
  el.querySelectorAll("[data-remove]").forEach((b) => b.addEventListener("click", () => {
    party = party.filter((p) => p.id !== b.dataset.remove);
    saveParty();
    renderParty();
  }));
}

function renderAdd() {
  const el = $("view-add");
  el.innerHTML = `
    <input class="search" id="search" type="search" placeholder="Name or number (e.g. Typhlosion)" autocomplete="off" enterkeyhint="search">
    <div id="results"></div>
  `;
  const search = $("search");
  const results = $("results");
  const paint = () => {
    const q = search.value.trim().toLowerCase();
    const list = !q
      ? SPECIES.slice(0, 20)
      : SPECIES.filter((s) => s.name.toLowerCase().includes(q) || String(s.id) === q || s.key.includes(q.replace(/\s+/g, "-"))).slice(0, 30);
    if (!list.length) {
      results.innerHTML = `<div class="empty">No matches.</div>`;
      return;
    }
    results.innerHTML = list.map((s) => `
      <button class="row" data-add="${s.id}">
        <span class="muted">#${String(s.id).padStart(3, "0")}</span>
        <span class="grow"><strong>${esc(s.name)}</strong></span>
        <span class="types">${s.types.map((t) => typeChip(t)).join("")}</span>
      </button>
    `).join("");
    results.querySelectorAll("[data-add]").forEach((b) => b.addEventListener("click", () => promptAdd(Number(b.dataset.add))));
  };
  search.addEventListener("input", paint);
  paint();
  setTimeout(() => search.focus(), 50);
}

function promptAdd(speciesId) {
  const sp = SPECIES_BY_ID.get(speciesId);
  const level = Number(window.prompt(`Level for ${sp.name}? (1–100)`, "25"));
  if (!Number.isFinite(level)) return;
  const entry = {
    id: crypto.randomUUID ? crypto.randomUUID() : String(Date.now()),
    speciesId,
    nickname: "",
    level: Math.min(100, Math.max(1, Math.round(level))),
    game: "crystal",
    selectedMoves: [],
    createdAt: new Date().toISOString(),
  };
  party.push(entry);
  saveParty();
  setView("detail", { detailId: entry.id });
}

function setLevel(entry, level) {
  entry.level = Math.min(100, Math.max(1, level));
  saveParty();
  renderDetail();
}

function toggleMove(entry, moveId) {
  const cur = entry.selectedMoves || [];
  if (cur.includes(moveId)) {
    entry.selectedMoves = cur.filter((id) => id !== moveId);
  } else if (cur.length < 4) {
    entry.selectedMoves = cur.concat(moveId);
  } else {
    return;
  }
  saveParty();
  renderDetail();
}

function applyRecommended(entry, rec) {
  entry.selectedMoves = rec.picked.map((p) => p.move.id);
  saveParty();
  renderDetail();
}

function moveRow(item, entry, opts = {}) {
  const m = item.move;
  const picked = (entry.selectedMoves || []).includes(m.id);
  const badges = [];
  badges.push(`<span class="chip" data-type="${m.type}">${esc(m.typeName)}</span>`);
  badges.push(`<span class="chip">${esc(m.category)}</span>`);
  if (item.source === "level-up") badges.push(`<span class="chip">Lv ${item.level}</span>`);
  if (item.source === "level-up-later") badges.push(`<span class="chip later">Lv ${item.level}</span>`);
  if (item.machine) {
    const buy = item.machineInfo && item.machineInfo.availability === "buyable";
    const isHm = item.source === "hm" || (item.machine || "").startsWith("HM");
    badges.push(`<span class="chip ${isHm ? "hm" : buy ? "buyable" : ""}">${esc(item.machine)}${buy ? " buyable" : ""}</span>`);
  }
  if (item.source === "tutor") badges.push(`<span class="chip tutor">Tutor</span>`);
  if (opts.stab) badges.push(`<span class="chip stab">STAB</span>`);
  const pow = m.variablePower ? "varies" : fmtStat(m.power, "power");
  const acc = m.accuracy == null ? "—" : m.accuracy;
  const why = item.reasons && item.reasons.length
    ? `<div class="why">${esc(item.reasons.join(" · "))}</div>`
    : "";
  return `<div class="move ${picked ? "picked" : ""}" data-move="${m.id}">
    <div class="grow">
      <div class="name">${esc(m.name)}</div>
      <div class="meta">${badges.join("")}</div>
      ${why}
    </div>
    <div class="statline">${pow} / ${acc}% / ${m.pp || "—"} PP</div>
  </div>`;
}

function renderDetail() {
  const el = $("view-detail");
  const entry = party.find((p) => p.id === detailId);
  if (!entry) {
    el.innerHTML = `<div class="empty">That party member is gone.</div>`;
    return;
  }
  const sp = SPECIES_BY_ID.get(entry.speciesId);
  const rec = recommend(sp, entry.level);
  const avail = availableMoves(sp, entry.level);
  const later = laterLevelUps(sp, entry.level);
  const eggs = sp.learnset.egg.map((e) => ({ move: moveOf(e.move), source: "egg" })).filter((e) => e.move);

  const groups = {
    "Level-up (at or below this level)": avail.filter((i) => i.source === "level-up"),
    "TMs": avail.filter((i) => i.source === "tm"),
    "HMs": avail.filter((i) => i.source === "hm"),
    "Move tutor": avail.filter((i) => i.source === "tutor"),
  };

  const selectedNote = `${(entry.selectedMoves || []).length}/4 selected — tap a move for details, or use the buttons below each row area after opening a move. Tap the name row to select.`;

  el.innerHTML = `
    <div class="card">
      <div class="party-head">
        <strong>${esc(sp.name)}</strong>
        <div class="types">${sp.types.map((t) => typeChip(t)).join("")}</div>
      </div>
      <div class="level-row">
        <button class="step" data-lvl="-1" aria-label="Lower level">−</button>
        <input id="lvl" type="number" min="1" max="100" value="${entry.level}">
        <button class="step" data-lvl="1" aria-label="Raise level">+</button>
        <span class="muted">Level</span>
      </div>
      ${sp.typeNote ? `<p class="muted">${esc(sp.typeNote)}</p>` : ""}
    </div>

    <h2>Recommended playthrough set</h2>
    <p class="why">${esc(rec.summary.join(" "))} You can ignore this and pick any four moves yourself.</p>
    ${rec.picked.map((i) => moveRow(i, entry, { stab: isStab(sp, i.move) })).join("")}
    <button class="primary" id="useRec" style="width:100%;margin:4px 0 8px">Use this set</button>

    <h2>Your four moves</h2>
    <p class="why">${esc(selectedNote)}</p>
    ${(entry.selectedMoves || []).length
      ? (entry.selectedMoves || []).map((id) => {
          const m = moveOf(id);
          return m ? moveRow({ move: m, source: "picked" }, entry, { stab: isStab(sp, m) }) : "";
        }).join("")
      : `<div class="empty" style="padding:12px">Nothing selected.</div>`}

    ${Object.entries(groups).map(([title, list]) => list.length ? `
      <h2>${esc(title)}</h2>
      ${title === "Move tutor" ? `<p class="note">${esc(DATA.tutor.location)}. ${esc(DATA.tutor.npc)} teaches Flamethrower, Thunderbolt, or Ice Beam for ${DATA.tutor.cost} ${DATA.tutor.costUnit} on ${DATA.tutor.days.join(" and ")}, after the Hall of Fame. ${DATA.tutor.limit}</p>` : ""}
      ${list.map((i) => moveRow(i, entry, { stab: isStab(sp, i.move) })).join("")}
    ` : "").join("")}

    ${later.length ? `<h2>Later level-up</h2>${later.map((i) => moveRow(i, entry, { stab: isStab(sp, i.move) })).join("")}` : ""}
    ${eggs.length ? `<h2>Egg moves (breeding only)</h2><p class="why">Not assumed available during a normal playthrough.</p>${eggs.map((i) => moveRow(i, entry, { stab: isStab(sp, i.move) })).join("")}` : ""}
  `;

  el.querySelector("[data-lvl='-1']").addEventListener("click", () => setLevel(entry, entry.level - 1));
  el.querySelector("[data-lvl='1']").addEventListener("click", () => setLevel(entry, entry.level + 1));
  $("lvl").addEventListener("change", (ev) => setLevel(entry, Number(ev.target.value) || entry.level));
  $("useRec").addEventListener("click", () => applyRecommended(entry, rec));
  el.querySelectorAll(".move[data-move]").forEach((row) => {
    row.addEventListener("click", () => openMoveSheet(entry, Number(row.dataset.move), sp));
  });
}

function openMoveSheet(entry, moveId, species) {
  const m = moveOf(moveId);
  const picked = (entry.selectedMoves || []).includes(m.id);
  const canPick = picked || (entry.selectedMoves || []).length < 4;
  const machine = Object.values(DATA.machines).find((x) => x.move === m.id);
  const tutor = DATA.tutor.moveIds.includes(m.id);
  $("sheetPanel").innerHTML = `
    <h2>${esc(m.name)}</h2>
    <div class="types">${typeChip(m.type, m.typeName)} <span class="chip">${esc(m.category)}</span>${isStab(species, m) ? `<span class="chip stab">STAB</span>` : ""}</div>
    <dl class="kv">
      <dt>Power</dt><dd>${m.variablePower ? "Variable (Gen II Hidden Power)" : fmtStat(m.power, "power")}</dd>
      <dt>Accuracy</dt><dd>${fmtStat(m.accuracy, "accuracy")}</dd>
      <dt>PP</dt><dd>${fmtStat(m.pp)}</dd>
      ${m.effectChance != null ? `<dt>Effect %</dt><dd>${m.effectChance}</dd>` : ""}
    </dl>
    ${m.flavor ? `<p><strong>Crystal text.</strong> ${esc(m.flavor)}</p>` : ""}
    ${m.shortEffect ? `<p><strong>Effect.</strong> ${esc(m.shortEffect)}</p>` : ""}
    ${machine ? `<p class="muted">${esc(machine.code)} · ${esc(machine.availability || "")}${machine.where ? " · " + esc(machine.where) : ""}${machine.cost ? " · " + esc(machine.cost) : ""}</p>` : ""}
    ${tutor ? `<p class="note">Goldenrod Game Corner tutor: 4000 coins, Wednesday or Saturday, after the Hall of Fame.</p>` : ""}
    <button class="primary" id="sheetPick" ${canPick ? "" : "disabled"} style="width:100%;margin-top:8px">${picked ? "Remove from set" : "Add to set"}</button>
    <button class="ghost" data-close style="width:100%;margin-top:8px">Close</button>
  `;
  $("sheet").classList.remove("hidden");
  $("sheetPick").addEventListener("click", () => {
    toggleMove(entry, m.id);
    closeSheet();
  });
}

function closeSheet() {
  $("sheet").classList.add("hidden");
}

async function boot() {
  try {
    const res = await fetch(DATA_URL);
    if (!res.ok) throw new Error(`Could not load ${DATA_URL} (${res.status})`);
    DATA = await res.json();
    MOVES = DATA.moves;
    SPECIES = DATA.species;
    SPECIES_BY_ID = new Map(SPECIES.map((s) => [s.id, s]));
  } catch (err) {
    const box = $("bootError");
    box.classList.remove("hidden");
    box.textContent = "Failed to load Crystal data. Serve this folder over HTTP (for example: python3 -m http.server) so data/crystal.json can be fetched. " + err.message;
    return;
  }

  $("backBtn").addEventListener("click", () => setView("party"));
  document.querySelectorAll(".tab").forEach((btn) => {
    btn.addEventListener("click", () => setView(btn.dataset.view));
  });
  $("sheet").addEventListener("click", (ev) => {
    if (ev.target.closest("[data-close]")) closeSheet();
  });
  setView("party");

  if ("serviceWorker" in navigator) {
    // Scope stays on this directory: "/" locally, "/crystal-moveset/" on Pages.
    navigator.serviceWorker.register("./sw.js", { scope: "./" }).catch(() => {});
  }
}

boot();
