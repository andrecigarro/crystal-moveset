/* Crystal Movesets — level-up advisor UI. Decisions live in advisor.js. */
"use strict";

const STORAGE_KEY = "crystal-moveset-party-v2";
const LEGACY_KEY = "crystal-moveset-party-v1";
const DATA_URL = "./data/crystal.json";
const EVO_URL = "./data/evolutions.json";
const PROG_URL = "./data/progress.json";
const GUIDE_URL = "./data/guide.json";
const PROGRESS_KEY = "crystal-moveset-progress-v1";
const BAG_KEY = "crystal-moveset-tm-bag-v1";
const WALK_KEY = "crystal-moveset-walk-v1";

let DATA = null;
let EVOS = {};
let PROGRESS = null;
let GUIDE = null;
let checkpointId = "new-bark";
let bag = { auto: true, overrides: {} };
let walkTicks = {};
let guideFinished = false;
let MOVES = null;
let SPECIES = [];
let SPECIES_BY_ID = new Map();
let HM_MOVES = new Set();
let view = "party";
let detailId = null;
let editIndex = null;
let party = [];

function $(id) { return document.getElementById(id); }

function esc(s) {
  return String(s ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function moveOf(id) {
  return id ? MOVES[String(id)] : null;
}

function typeChip(typeKey, name) {
  const label = name || (typeKey === "unknown" ? "???" : typeKey);
  return `<span class="chip" data-type="${typeKey}">${esc(label)}</span>`;
}

function loadRawParty() {
  try {
    const current = localStorage.getItem(STORAGE_KEY);
    if (current) return JSON.parse(current);
    const legacy = localStorage.getItem(LEGACY_KEY);
    return legacy ? JSON.parse(legacy) : [];
  } catch {
    return [];
  }
}

function saveParty() {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(party));
}

function hmRoleOf(entry) {
  return CrystalHmPlanner && CrystalHmPlanner.hmRoleOf
    ? CrystalHmPlanner.hmRoleOf(entry)
    : (entry && (entry.hmRole === "helper" || entry.hmRole === "no-hms") ? entry.hmRole : "main");
}

function setHmRole(id, role) {
  const entry = entryById(id);
  if (!entry) return;
  entry.hmRole = role === "helper" || role === "no-hms" ? role : "main";
  saveParty();
  if (view === "party") renderParty();
  if (view === "guide") renderGuide();
  if (view === "detail") renderDetail();
}

function hmRoleControl(entry) {
  const role = hmRoleOf(entry);
  const options = [
    ["main", "Main"],
    ["helper", "HM helper"],
    ["no-hms", "No HMs"],
  ];
  return `<div class="hm-role" role="group" aria-label="HM role">
    ${options.map(([value, label]) => `<button type="button" class="${role === value ? "on" : ""}" data-hm-role="${esc(entry.id)}" data-role="${value}">${label}</button>`).join("")}
  </div>`;
}

function hmActionButtons(people) {
  if (!people || !people.length) return "";
  return `<div class="hm-actions">${people.map((person) => {
    const skip = person.role !== "no-hms"
      ? `<button type="button" data-hm-role="${esc(person.id)}" data-role="no-hms">Skip ${esc(person.name)}</button>`
      : "";
    const helper = person.role !== "helper"
      ? `<button type="button" data-hm-role="${esc(person.id)}" data-role="helper">Use as HM helper</button>`
      : "";
    return skip + helper;
  }).join("")}</div>`;
}

function bindHmRoleButtons(root) {
  (root || document).querySelectorAll("[data-hm-role]").forEach((btn) => {
    btn.addEventListener("click", (ev) => {
      ev.preventDefault();
      ev.stopPropagation();
      setHmRole(btn.dataset.hmRole, btn.dataset.role);
    });
  });
}

function entryById(id) {
  return party.find((row) => row.id === id);
}

function speciesOf(entry) {
  return SPECIES_BY_ID.get(entry.speciesId);
}

function fmtMove(move) {
  if (!move) return "Empty";
  const power = CrystalAdvisor.powerLabel(move);
  const acc = move.accuracy == null ? "—" : move.accuracy + "%";
  const pp = move.pp == null ? "—" : move.pp;
  return `${move.typeName} · ${move.category} · ${power} pow · ${acc} acc · ${pp} PP`;
}

function moveLine(id) {
  const move = moveOf(id);
  return move ? move.name : "Empty";
}

function record(entry, row) {
  entry.history = entry.history || [];
  entry.history.push(Object.assign({ at: new Date().toISOString(), level: entry.level, speciesId: entry.speciesId }, row));
}

function setView(name, opts) {
  if (opts && opts.detailId != null) detailId = opts.detailId;
  const entry = detailId ? entryById(detailId) : null;
  if (entry && entry.pending && entry.pending.length && (name === "detail" || name === "learn" || name === "evolve")) {
    name = entry.pending[0].kind === "learn" ? "learn" : "evolve";
  }
  view = name;
  for (const id of ["party", "add", "detail", "learn", "evolve", "guide"]) {
    $("view-" + id).classList.toggle("hidden", name !== id);
  }
  $("backBtn").classList.toggle("hidden", name === "party" || name === "add" || name === "guide");
  $("tabbar").classList.toggle("hidden", name === "learn" || name === "evolve");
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
  } else if (name === "detail") {
    renderDetail();
  } else if (name === "learn") {
    renderLearn();
  } else if (name === "evolve") {
    renderEvolve();
  } else if (name === "guide") {
    $("screenTitle").textContent = "Guide";
    $("screenSub").textContent = CrystalProgress.checkpointName(PROGRESS, checkpointId);
    renderGuide();
    scrollGuideToCurrent();
  }
  if (name !== "guide") resetViewScroll();
}

function resetViewScroll() {
  window.scrollTo(0, 0);
  document.documentElement.scrollTop = 0;
  document.body.scrollTop = 0;
  const main = document.querySelector("main");
  if (main) main.scrollTop = 0;
}

function tmBagSection() {
  if (!PROGRESS || !DATA) return "";
  const owned = Object.entries(PROGRESS.machines).filter(([code, info]) => {
    return CrystalProgress.possession(PROGRESS, code, checkpointId, bag) !== "missing" || CrystalProgress.isReached(PROGRESS, checkpointId, info.checkpoint);
  });
  const rows = owned.map(([code, info]) => {
    const machine = DATA.machines[code];
    const move = machine ? moveOf(machine.move) : null;
    const state = CrystalProgress.possession(PROGRESS, code, checkpointId, bag);
    return `<div class="bag-row">
      <strong>${esc(code)} ${esc(move ? move.name : "")}</strong>
      <p class="why">${esc(info.where)}</p>
      <div class="bag-actions">
        <button data-bag="${esc(code)}" data-state="have" ${state === "have" ? "class=\"primary\"" : ""}>Have</button>
        <button data-bag="${esc(code)}" data-state="used" ${state === "used" ? "class=\"primary\"" : ""}>Used</button>
        <button data-bag="${esc(code)}" data-state="missing" ${state === "missing" ? "class=\"primary\"" : ""}>Don't have</button>
      </div>
    </div>`;
  }).join("");
  return `<details class="hm-strip tm-bag">
    <summary>TM / HM Bag</summary>
    <div class="bag-body">
      <p class="why">Mark single-use TMs used after you teach them. Auto bag treats reached TMs as owned until you change them.</p>
      <button id="autoBag" class="${bag.auto ? "primary" : ""}">${bag.auto ? "Auto bag: on" : "Auto bag: off"}</button>
      ${rows || `<p class="why">Nothing at this point yet.</p>`}
    </div>
  </details>`;
}

function bindTmBag(root) {
  const el = root || document;
  const auto = el.querySelector("#autoBag");
  if (auto) {
    auto.addEventListener("click", () => {
      bag.auto = !bag.auto;
      saveProgress();
      if (view === "party") renderParty();
    });
  }
  el.querySelectorAll("[data-bag]").forEach((btn) => {
    btn.addEventListener("click", () => {
      bag.overrides = bag.overrides || {};
      bag.overrides[btn.dataset.bag] = btn.dataset.state;
      saveProgress();
      if (view === "party") renderParty();
    });
  });
}

function renderParty() {
  const el = $("view-party");
  const bagHtml = tmBagSection();
  if (!party.length) {
    el.innerHTML = `${bagHtml}<div class="empty">No Pokémon yet. Add one, then raise its level when it does in the game.</div>`;
    bindTmBag(el);
    return;
  }
  el.innerHTML = bagHtml + party.map((row) => {
    const species = speciesOf(row);
    if (!species) return "";
    const moves = (row.moves || []).map(moveLine).join(" · ");
    const waiting = row.pending && row.pending.length ? `<p class="why">A level-up choice is waiting.</p>` : "";
    return `<article class="card">
      <div class="party-head">
        <div>
          <strong>${esc(row.nickname || species.name)}</strong>
          <div class="muted">Lv. ${row.level}</div>
        </div>
        <div class="types">${species.types.map((type) => typeChip(type)).join("")}</div>
      </div>
      <p class="why">${esc(moves)}</p>
      ${hmRoleControl(row)}
      ${waiting}
      <div style="display:flex;gap:8px;margin-top:10px">
        <button class="primary grow" data-open="${esc(row.id)}">Level up</button>
        <button class="remove" data-remove="${esc(row.id)}">Remove</button>
      </div>
    </article>`;
  }).join("");
  bindTmBag(el);
  bindHmRoleButtons(el);
  el.querySelectorAll("[data-open]").forEach((btn) => {
    btn.addEventListener("click", () => setView("detail", { detailId: btn.dataset.open }));
  });
  el.querySelectorAll("[data-remove]").forEach((btn) => {
    btn.addEventListener("click", () => {
      party = party.filter((row) => row.id !== btn.dataset.remove);
      saveParty();
      renderParty();
      if (view === "guide") renderGuide();
    });
  });
}

function renderAdd() {
  const el = $("view-add");
  el.innerHTML = `
    <input class="search" id="search" type="search" placeholder="Name or number" autocomplete="off">
    <div id="results"></div>
  `;
  const search = $("search");
  const results = $("results");
  const paint = () => {
    const query = search.value.trim().toLowerCase();
    const list = !query
      ? SPECIES.slice(0, 20)
      : SPECIES.filter((species) => species.name.toLowerCase().includes(query) || String(species.id) === query || species.key.includes(query.replace(/\s+/g, "-"))).slice(0, 30);
    results.innerHTML = list.length ? list.map((species) => `
      <button class="row" data-add="${species.id}">
        <span class="muted">#${String(species.id).padStart(3, "0")}</span>
        <span class="grow"><strong>${esc(species.name)}</strong></span>
        <span class="types">${species.types.map((type) => typeChip(type)).join("")}</span>
      </button>
    `).join("") : `<div class="empty">No matches.</div>`;
    results.querySelectorAll("[data-add]").forEach((btn) => {
      btn.addEventListener("click", () => promptAdd(Number(btn.dataset.add)));
    });
  };
  search.addEventListener("input", paint);
  paint();
  setTimeout(() => search.focus({ preventScroll: true }), 50);
}

function promptAdd(speciesId) {
  const species = SPECIES_BY_ID.get(speciesId);
  const level = Number(window.prompt(`Level for ${species.name}? (1–100)`, "5"));
  if (!Number.isFinite(level)) return;
  const entry = CrystalAdvisor.migrateEntry({
    id: crypto.randomUUID ? crypto.randomUUID() : String(Date.now()),
    speciesId,
    nickname: "",
    level: Math.min(100, Math.max(1, Math.round(level))),
    game: "crystal",
    selectedMoves: [],
    hmRole: "main",
    createdAt: new Date().toISOString(),
  }, species);
  const evo = CrystalAdvisor.levelEvolution(speciesId, EVOS);
  if (evo && entry.level >= evo.level) {
    entry.pending = [{
      kind: "evolve",
      level: entry.level,
      speciesId,
      intoId: evo.into,
      method: "level",
      evoLevel: evo.level,
    }];
  }
  party.push(entry);
  saveParty();
  setView("detail", { detailId: entry.id });
}

function changeLevel(entry, toLevel) {
  const next = Math.min(100, Math.max(1, Math.round(toLevel)));
  if (entry.pending && entry.pending.length) return;
  if (next === entry.level) return;
  const species = speciesOf(entry);
  if (next > entry.level) {
    entry.pending = CrystalAdvisor.planLevelUp(species, entry.level, next, EVOS);
  }
  entry.level = next;
  saveParty();
  setView(entry.pending && entry.pending.length ? "learn" : "detail", { detailId: entry.id });
}

function renderDetail() {
  const entry = entryById(detailId);
  const el = $("view-detail");
  if (!entry) {
    el.innerHTML = `<div class="empty">That party member is gone.</div>`;
    return;
  }
  const species = speciesOf(entry);
  $("screenTitle").textContent = entry.nickname || species.name;
  $("screenSub").textContent = `Lv. ${entry.level} · ${DATA.gameName}`;
  const evo = CrystalAdvisor.levelEvolution(species.id, EVOS);
  const canLevelEvolve = evo && entry.level >= evo.level;
  const manual = CrystalAdvisor.otherEvolutions(species.id, EVOS);
  const upcoming = CrystalAdvisor.upcomingMoves(species, entry.level, 4);
  const history = (entry.history || []).slice(-4).reverse();
  el.innerHTML = `
    <div class="card">
      <div class="party-head">
        <strong>${esc(species.name)}</strong>
        <div class="types">${species.types.map((type) => typeChip(type)).join("")}</div>
      </div>
    </div>
    <button class="primary plus" id="plus">+1 level</button>
    <div class="level-row">
      <button class="step" id="minus" aria-label="Lower level">−</button>
      <input id="lvl" type="number" min="1" max="100" value="${entry.level}">
      <button id="setLevel">Set</button>
      <span class="muted">Level</span>
    </div>
    ${canLevelEvolve ? `<button class="primary" id="evolveNow" style="width:100%;margin-bottom:8px">Evolve into ${esc(SPECIES_BY_ID.get(evo.into).name)}</button>` : ""}
    ${manual.length ? `<button id="manualEvo" style="width:100%;margin-bottom:8px">Evolve another way</button>` : ""}
    <h2>Current moves</h2>
    <p class="why">These are the four moves it has now. Tap one to change it.</p>
    ${(entry.moves || []).map((id, index) => {
      const move = moveOf(id);
      return `<button class="move" data-edit="${index}">
        <div class="grow">
          <div class="name">${esc(moveLine(id))}</div>
          <div class="why">${esc(move ? fmtMove(move) : "Empty slot")}</div>
        </div>
      </button>`;
    }).join("")}
    <h2>Coming up</h2>
    ${upcoming.length ? upcoming.map((row) => `<p class="why">Lv ${row.level} · ${esc(moveOf(row.moveId).name)}</p>`).join("") : `<p class="why">No further level-up moves.</p>`}
    ${history.length ? `<h2>Recent choices</h2>${history.map((row) => `<p class="why">${esc(historyText(row))}</p>`).join("")}` : ""}
    ${tmSection(entry, species)}
    ${matchupLine()}
  `;
  $("plus").addEventListener("click", () => changeLevel(entry, entry.level + 1));
  $("minus").addEventListener("click", () => changeLevel(entry, entry.level - 1));
  $("setLevel").addEventListener("click", () => changeLevel(entry, Number($("lvl").value)));
  const evolveNow = $("evolveNow");
  if (evolveNow) {
    evolveNow.addEventListener("click", () => {
      entry.pending = [{
        kind: "evolve",
        level: entry.level,
        speciesId: species.id,
        intoId: evo.into,
        method: "level",
        evoLevel: evo.level,
      }];
      saveParty();
      setView("evolve", { detailId: entry.id });
    });
  }
  const manualBtn = $("manualEvo");
  if (manualBtn) manualBtn.addEventListener("click", () => openManualEvolve(entry, manual));
  el.querySelectorAll("[data-edit]").forEach((btn) => {
    btn.addEventListener("click", () => openMoveEditor(entry, Number(btn.dataset.edit)));
  });
}

function tmSection(entry, species) {
  const result = CrystalProgress.suggestions({
    advisor: CrystalAdvisor,
    species,
    moves: entry.moves,
    party,
    checkpointId,
    bag,
    data: DATA,
    progress: PROGRESS,
    hmMoveIds: HM_MOVES,
  });
  const lines = (result.listed || []).map((row) => {
    const move = moveOf(row.moveId);
    const single = row.advice && !row.repeatable;
    const who = !row.advice
      ? ""
      : row.best && row.best.speciesId !== species.id
        ? ` Single-use: ${row.best.name} benefits more (${row.best.delta}).`
        : single
          ? ` Single-use. ${row.advice.reason}`
          : ` ${row.advice.reason}`;
    return `<p class="where"><strong>${esc(row.code)} ${esc(move.name)}</strong> ${esc(row.obtain)}${esc(who)}</p>`;
  }).join("");
  const tutor = (result.tutorMoves || []).map((row) => {
    const move = moveOf(row.moveId);
    return `<p class="where"><strong>Tutor ${esc(move.name)}</strong> ${esc(row.obtain)}</p>`;
  }).join("");
  if (!lines && !tutor) return "";
  return `<h2>TMs and HMs</h2>${lines}${tutor}`;
}

function speciesFromAsm(name) {
  const folded = name.toLowerCase().replace(/_/g, "");
  return SPECIES.find((species) => species.key.replace(/-/g, "") === folded);
}

let guideStepId = "";

function guideSteps() {
  return (GUIDE && GUIDE.steps) || [];
}

function stepIndexFromProgress() {
  return CrystalProgress.guideStepIndexFromSaved(guideSteps(), PROGRESS, {
    checkpointId,
    stepId: guideStepId,
  });
}

function applyGuideState(state) {
  guideStepId = state.stepId || "";
  checkpointId = state.checkpointId || checkpointId;
  guideFinished = !!state.finished;
  saveProgress();
}

function setGuideHere(stepId) {
  const steps = guideSteps();
  const index = steps.findIndex((step) => step.id === stepId);
  if (index < 0) return;
  applyGuideState(CrystalProgress.applyGuideHere(steps, PROGRESS, index));
  if (view === "guide") {
    $("screenSub").textContent = CrystalProgress.checkpointName(PROGRESS, checkpointId);
    renderGuide();
    scrollGuideToCurrent();
  } else if (view === "party") {
    renderParty();
  }
}

function setGuideChecked(stepId, checked) {
  const steps = guideSteps();
  const index = steps.findIndex((step) => step.id === stepId);
  if (index < 0) return;
  applyGuideState(CrystalProgress.checkGuideStep(steps, PROGRESS, index, checked));
  if (view === "guide") {
    $("screenSub").textContent = CrystalProgress.checkpointName(PROGRESS, checkpointId);
    renderGuide();
    scrollGuideToCurrent();
  } else if (view === "party") {
    renderParty();
  }
}

function scrollGuideToCurrent() {
  const stepId = guideStepId || (guideSteps()[stepIndexFromProgress()] || {}).id;
  const node = stepId ? document.getElementById("step-" + stepId) : null;
  if (!node) return;
  document.querySelectorAll("#view-guide details.area").forEach((area) => {
    const isHere = area.id === "step-" + stepId;
    area.classList.toggle("here", isHere);
    if (isHere) area.open = true;
    else if (area.classList.contains("done")) area.open = false;
  });
  const jump = () => node.scrollIntoView({ block: "start", inline: "nearest" });
  jump();
  requestAnimationFrame(jump);
}

function flattenTrainers(step) {
  const rows = [];
  for (const map of step.maps) {
    for (const trainer of map.trainers) rows.push(trainer);
  }
  return rows;
}

function currentAce() {
  const step = guideSteps()[stepIndexFromProgress()];
  if (!step) return null;
  const leaders = flattenTrainers(step).filter((trainer) => trainer.team && trainer.team.length);
  const leader = leaders.find((trainer) => /GYM|FALKNER|WHITNEY|BUGSY|MORTY|CHUCK|JASMINE|PRYCE|CLAIR|BROCK|MISTY|BLAINE|RED/i.test(trainer.id + trainer.class + trainer.name)) || leaders[leaders.length - 1];
  if (!leader) return null;
  const ace = leader.team[leader.team.length - 1];
  return { trainer: leader.name, ace };
}

function matchupLine() {
  const fight = currentAce();
  if (!fight) return "";
  const species = speciesFromAsm(fight.ace.symbol || fight.ace.species);
  if (!species) return "";
  const helpful = CrystalProgress.helpfulTypes(species.types, DATA.typeChart);
  const names = helpful.slice(0, 3).map((type) => type[0].toUpperCase() + type.slice(1));
  const hint = names.length ? `${names.join(", ")} moves help against ${species.name}.` : "";
  return `<h2>Next fight</h2><p class="why">${esc(fight.trainer)}'s ${esc(species.name)} is next, level ${fight.ace.level}. ${esc(hint)}</p>`;
}

function levelText(mon) {
  return mon.min === mon.max ? `Lv ${mon.min}` : `Lv ${mon.min}–${mon.max}`;
}

function hmCoverageStrip(here) {
  if (!GUIDE || !DATA || !window.CrystalHmPlanner) return "";
  const rows = CrystalHmPlanner.coverage({ data: DATA, party });
  const pills = rows.map((row) => {
    const who = CrystalHmPlanner.coverageWho(row);
    return `<span class="hm-pill ${row.covered ? "ok" : "miss"}">${esc(row.short)}<span class="who">${esc(who)}</span></span>`;
  }).join("");
  const actions = hmActionButtons(CrystalHmPlanner.canLearnActions(rows));
  return `<details class="hm-strip" open>
    <summary>HM coverage</summary>
    <div class="hm-pills">${pills}</div>
    ${actions}
  </details>`;
}

function hmStepCallouts(stepIndex) {
  if (!GUIDE || !DATA || !window.CrystalHmPlanner) return "";
  const plan = CrystalHmPlanner.planStep({ guide: GUIDE, data: DATA, party, stepIndex });
  const box = plan.showCatchBox
    ? `<div class="hm-catch">
        <strong>Catch for HMs</strong>
        ${(plan.groups || plan.uncovered).map((group) => {
          const labels = group.labels || [group.label];
          const lines = group.lines || [];
          const notes = (group.notes || (group.note ? [group.note] : [])).map((note) => `<p>${esc(note)}</p>`).join("");
          const recs = lines.length
            ? lines.map((line) => `<p>${esc(line)}</p>`).join("")
            : `<p>No reachable catch for ${esc(labels.join(", "))} is listed yet.</p>`;
          const when = group.upcoming ? " and coming up" : " and needed here";
          const verb = labels.length > 1 ? " are" : " is";
          return `<p>${esc(labels.join(", "))}${verb} uncovered${when}.</p>${notes}${recs}`;
        }).join("")}
        ${hmActionButtons(plan.actions || [])}
      </div>`
    : "";
  const covered = plan.covered.map((row) => `<p class="hm-ok">${esc(row.line)}</p>`).join("");
  return box + covered;
}

const ROD_ITEMS = ["OLD_ROD", "GOOD_ROD", "SUPER_ROD"];

function rodEntries() {
  const found = [];
  guideSteps().forEach((step, index) => {
    for (const map of step.maps || []) {
      for (const npc of map.npcs || []) {
        for (const gift of npc.gifts || []) {
          if (!ROD_ITEMS.includes(gift.item)) continue;
          if (found.some((row) => row.item === gift.item)) continue;
          found.push({
            item: gift.item,
            name: gift.name,
            npc: npc.name,
            where: npc.where,
            stepId: step.id,
            stepTitle: step.title,
            stepIndex: index,
            progress: step.progress,
          });
        }
      }
    }
  });
  return ROD_ITEMS.map((item) => found.find((row) => row.item === item)).filter(Boolean);
}

function rodsStrip() {
  const rows = rodEntries();
  if (!rows.length) return "";
  const items = rows.map((row) => {
    const reached = CrystalProgress.isReached(PROGRESS, checkpointId, row.progress);
    return `<button type="button" class="rod-row ${reached ? "ok" : "later"}" data-jump-step="${esc(row.stepId)}">
      <span class="rod-name">${esc(row.name)}</span>
      <span class="rod-meta">${esc(row.npc)} · ${esc(row.where)} · ${esc(row.stepTitle)}</span>
      <span class="rod-state">${reached ? "Reached" : "Ahead"}</span>
    </button>`;
  }).join("");
  return `<details class="hm-strip rod-strip">
    <summary>Rods &amp; Key Gear</summary>
    <div class="rod-list">${items}</div>
  </details>`;
}

function jumpToGuideStep(stepId) {
  const node = document.getElementById("step-" + stepId);
  if (!node) return;
  document.querySelectorAll("#view-guide details.area").forEach((area) => {
    if (area.id === "step-" + stepId) area.open = true;
  });
  node.scrollIntoView({ block: "start" });
}

function renderGuide() {
  const el = $("view-guide");
  const steps = guideSteps();
  const here = stepIndexFromProgress();
  guideStepId = steps[here] ? steps[here].id : "";
  const blocks = steps.map((step, index) => {
    const items = step.maps.flatMap((map) => map.items.map((item) => `${item.name}${item.note ? " (" + item.note + ")" : ""} · ${item.kind} · ${item.where}`));
    const npcs = step.maps.flatMap((map) => map.npcs.map((npc) => `${npc.name} · ${npc.where}${npc.line ? " — " + npc.line : ""}`));
    const trainers = step.maps.flatMap((map) => map.trainers.map((trainer) => {
      const team = trainer.team.map((mon) => `${mon.species} ${mon.level}`).join(", ");
      const extra = trainer.line ? " — " + trainer.line : "";
      return `${trainer.name}: ${team} · ${trainer.where}${trainer.phone ? " · phone number" : ""}${extra}`;
    }));
    const wild = step.maps.flatMap((map) => map.wild.map((mon) => `${mon.species} ${levelText(mon)} · ${mon.time}`));
    const shops = step.maps.flatMap((map) => map.marts.map((mart) => mart.items.join(", ")));
    const section = (title, rows) => rows.length
      ? `<details class="fold"><summary>${title} (${rows.length})</summary><div class="body">${rows.map((row) => `<p class="where">${esc(row)}</p>`).join("")}</div></details>`
      : "";
    const done = CrystalProgress.isGuideStepDone(index, here, guideFinished);
    const hereLabel = index === here ? (guideFinished && index === steps.length - 1 ? " · done" : " · you are here") : "";
    return `<details class="area ${index === here ? "here" : ""} ${done ? "done" : ""}" id="step-${esc(step.id)}" ${index === here ? "open" : ""}>
      <summary>
        <label class="step-check">
          <input type="checkbox" data-step-check="${esc(step.id)}" ${done ? "checked" : ""} aria-label="Mark ${esc(step.title)} done">
        </label>
        <span class="step-title">${esc(step.title)}${hereLabel}</span>
      </summary>
      <div class="body">
        <div class="step-actions">
          <button type="button" data-here="${esc(step.id)}">I'm here</button>
          <button type="button" class="primary" data-done="${esc(step.id)}">${done ? "Done" : "Mark done"}</button>
        </div>
        ${hmStepCallouts(index)}
        ${step.next.split("\n\n").map((paragraph) => `<p>${esc(paragraph)}</p>`).join("")}
        ${(step.gates || []).map((gate) => `<p class="why">${esc(gate)}</p>`).join("")}
        ${section("Items", items)}
        ${section("NPCs", npcs)}
        ${section("Trainers", trainers)}
        ${section("Wild", wild)}
        ${section("Shop", shops)}
      </div>
    </details>`;
  }).join("");
  el.innerHTML = `${hmCoverageStrip(here)}${rodsStrip()}<button class="primary" id="jumpHere" style="width:100%;margin-bottom:10px">Jump to current step</button>${blocks}`;
  bindHmRoleButtons(el);
  const jump = $("jumpHere");
  if (jump) {
    jump.addEventListener("click", () => scrollGuideToCurrent());
  }
  el.querySelectorAll("[data-jump-step]").forEach((btn) => {
    btn.addEventListener("click", () => jumpToGuideStep(btn.dataset.jumpStep));
  });
  el.querySelectorAll(".step-check").forEach((label) => {
    label.addEventListener("click", (ev) => ev.stopPropagation());
  });
  el.querySelectorAll("[data-step-check]").forEach((box) => {
    box.addEventListener("click", (ev) => ev.stopPropagation());
    box.addEventListener("change", () => setGuideChecked(box.dataset.stepCheck, box.checked));
  });
  el.querySelectorAll("[data-here]").forEach((btn) => {
    btn.addEventListener("click", () => setGuideHere(btn.dataset.here));
  });
  el.querySelectorAll("[data-done]").forEach((btn) => {
    btn.addEventListener("click", () => setGuideChecked(btn.dataset.done, true));
  });
}

function loadProgress() {
  try {
    walkTicks = JSON.parse(localStorage.getItem(WALK_KEY) || "{}") || {};
  } catch { walkTicks = {}; }
  try {
    const raw = localStorage.getItem(PROGRESS_KEY);
    if (raw) {
      const saved = JSON.parse(raw);
      checkpointId = saved.checkpointId || checkpointId;
      guideStepId = saved.stepId || "";
      guideFinished = !!saved.finished;
    }
  } catch { /* keep default */ }
  try {
    const raw = localStorage.getItem(BAG_KEY);
    if (raw) bag = Object.assign({ auto: true, overrides: {} }, JSON.parse(raw));
  } catch { /* keep default */ }
  if (GUIDE && PROGRESS) {
    const steps = guideSteps();
    const here = stepIndexFromProgress();
    if (steps[here]) {
      guideStepId = steps[here].id;
      checkpointId = CrystalProgress.checkpointFromStep(steps, PROGRESS, here);
    }
  }
}

function saveProgress() {
  localStorage.setItem(PROGRESS_KEY, JSON.stringify({
    checkpointId,
    stepId: guideStepId,
    finished: guideFinished,
  }));
  localStorage.setItem(BAG_KEY, JSON.stringify(bag));
  localStorage.setItem(WALK_KEY, JSON.stringify(walkTicks));
}

function historyText(row) {
  const move = moveOf(row.moveId);
  const replaced = moveOf(row.replacedId);
  if (row.kind === "skipped") return `Lv ${row.level}: skipped ${move ? move.name : "a move"}`;
  if (row.kind === "replaced") return `Lv ${row.level}: ${move ? move.name : "move"} replaced ${replaced ? replaced.name : "a move"}`;
  if (row.kind === "learned") return `Lv ${row.level}: learned ${move ? move.name : "a move"}`;
  if (row.kind === "evolved") return `Lv ${row.level}: evolved into ${SPECIES_BY_ID.get(row.intoId).name}`;
  if (row.kind === "edited") return `Edited slot to ${move ? move.name : "empty"}`;
  if (row.kind === "declined-evolution") return `Lv ${row.level}: did not evolve`;
  return row.kind;
}

function renderLearn() {
  const entry = entryById(detailId);
  const el = $("view-learn");
  if (!entry || !entry.pending || !entry.pending.length || entry.pending[0].kind !== "learn") {
    setView("detail");
    return;
  }
  const event = entry.pending[0];
  const species = SPECIES_BY_ID.get(event.speciesId) || speciesOf(entry);
  const move = moveOf(event.moveId);
  const advice = CrystalAdvisor.adviseLearn({
    species,
    moves: entry.moves,
    newMoveId: event.moveId,
    moveById: MOVES,
    chart: DATA.typeChart,
    hmMoveIds: HM_MOVES,
    upcoming: CrystalAdvisor.upcomingMoves(species, event.level, 4),
  });
  const left = entry.pending.length;
  $("screenTitle").textContent = move.name;
  $("screenSub").textContent = `Level ${event.level} · ${left} decision${left === 1 ? "" : "s"} left`;
  const recommended = advice.recommendation;
  el.innerHTML = `
    <div class="learn-grid">
      <div>
        <div class="card">
          <div class="party-head">
            <strong>${esc(move.name)}</strong>
            <div class="types">${typeChip(move.type, move.typeName)} ${typeChip(move.category)}</div>
          </div>
          <p class="why">${esc(fmtMove(move))}</p>
          ${move.flavor ? `<p class="why">${esc(move.flavor)}</p>` : ""}
        </div>
        <p class="reason">${esc(advice.reason)}</p>
        <p class="warn">${esc(advice.skipWarning)}</p>
        ${advice.hmNote ? `<p class="warn">${esc(advice.hmNote)}</p>` : ""}
        <h2>Coming up</h2>
        ${advice.upcoming.length ? advice.upcoming.map((row) => `<p class="why">Lv ${row.level} · ${esc(moveOf(row.moveId).name)}</p>`).join("") : `<p class="why">Nothing else soon.</p>`}
      </div>
      <div>
        <h2>Keep or replace</h2>
        ${advice.options.map((option, index) => option.action === "skip" ? "" : optionButton(option, recommended, entry, index)).join("")}
        <button class="move ${recommended.action === "skip" ? "recommended" : ""}" id="skip">
          <div class="grow">
            <div class="name">Skip ${esc(move.name)}</div>
            <div class="why">Score if you keep the set: ${advice.options[0].score}</div>
          </div>
        </button>
      </div>
    </div>
  `;
  el.querySelectorAll("[data-option]").forEach((btn) => {
    btn.addEventListener("click", () => {
      if (btn.dataset.hm === "true") return;
      applyLearn(entry, advice.options[Number(btn.dataset.option)]);
    });
  });
  $("skip").addEventListener("click", () => applyLearn(entry, advice.options[0]));
}

function optionButton(option, recommended, entry, index) {
  const current = entry.moves[option.index];
  const currentMove = moveOf(current);
  const isRec = recommended.action === option.action && recommended.index === option.index;
  const label = option.action === "fill" ? "Learn into empty slot" : `Replace ${currentMove ? currentMove.name : "empty"}`;
  const note = option.hm
    ? "HM — can't forget it here"
    : option.onlyAnswer.length
      ? `Only answer to ${option.onlyAnswer.join(", ")}`
      : `Set score ${option.score}`;
  return `<button class="move option ${isRec ? "recommended" : ""}" data-option="${index}" data-hm="${option.hm ? "true" : "false"}" ${option.hm ? "disabled" : ""}>
    <div class="grow">
      <div class="name">${esc(label)}${isRec ? " · suggested" : ""}</div>
      <div class="why">${esc(note)}</div>
    </div>
    <div class="score">${option.score}</div>
  </button>`;
}

function applyLearn(entry, option) {
  const event = entry.pending[0];
  if (option.action === "skip") {
    record(entry, { kind: "skipped", moveId: event.moveId });
  } else {
    const replacedId = entry.moves[option.index];
    entry.moves[option.index] = event.moveId;
    record(entry, {
      kind: replacedId ? "replaced" : "learned",
      moveId: event.moveId,
      replacedId: replacedId || null,
    });
  }
  entry.pending.shift();
  saveParty();
  setView("detail", { detailId: entry.id });
}

function renderEvolve() {
  const entry = entryById(detailId);
  const el = $("view-evolve");
  if (!entry || !entry.pending || entry.pending[0].kind !== "evolve") {
    setView("detail");
    return;
  }
  const event = entry.pending[0];
  const pre = SPECIES_BY_ID.get(event.speciesId);
  const next = SPECIES_BY_ID.get(event.intoId);
  const notes = CrystalAdvisor.evolutionNotes(pre, next, entry.level, MOVES);
  $("screenTitle").textContent = "Evolve?";
  $("screenSub").textContent = `${pre.name} → ${next.name}`;
  el.innerHTML = `
    <div class="card">
      <strong>${esc(pre.name)}</strong> can evolve into <strong>${esc(next.name)}</strong>.
      <p class="why">Crystal offers evolution after the level-up moves for this level. You can refuse it. B cancels evolution in the game, and an Everstone blocks it.</p>
    </div>
    ${notes.length ? `<h2>What changes</h2>${notes.map((note) => `<p class="why">${esc(note)}</p>`).join("")}` : `<p class="why">No level-up move is delayed or skipped by evolving now.</p>`}
    <button class="primary plus" id="doEvolve">Evolve into ${esc(next.name)}</button>
    <button id="noEvolve" style="width:100%">Not yet</button>
  `;
  $("doEvolve").addEventListener("click", () => acceptEvolution(entry, next.id));
  $("noEvolve").addEventListener("click", () => {
    record(entry, { kind: "declined-evolution", intoId: next.id });
    entry.pending.shift();
    saveParty();
    setView("detail", { detailId: entry.id });
  });
}

function acceptEvolution(entry, intoId) {
  const from = SPECIES_BY_ID.get(entry.speciesId);
  entry.pending.shift();
  entry.speciesId = intoId;
  record(entry, { kind: "evolved", intoId, fromId: from.id });
  const next = SPECIES_BY_ID.get(intoId);
  const extra = CrystalAdvisor.postEvolutionLearns(next, entry.level, entry.moves);
  entry.pending = extra.concat(entry.pending || []);
  saveParty();
  setView("detail", { detailId: entry.id });
}

function openManualEvolve(entry, rows) {
  const panel = $("sheetPanel");
  panel.innerHTML = `<h2>Evolve ${esc(speciesOf(entry).name)}</h2>
    <p class="why">These are not level-up evolutions. Pick the one you did in the game.</p>
    ${rows.map((row, index) => {
      const name = SPECIES_BY_ID.get(row.into).name;
      return `<button class="move" data-evo="${index}"><div class="grow"><div class="name">${esc(name)}</div><div class="why">${esc(evoLabel(row))}</div></div></button>`;
    }).join("")}
    <button class="ghost" data-close style="width:100%">Close</button>`;
  $("sheet").classList.remove("hidden");
  panel.querySelectorAll("[data-evo]").forEach((btn) => {
    btn.addEventListener("click", () => {
      closeSheet();
      acceptEvolution(entry, rows[Number(btn.dataset.evo)].into);
    });
  });
}

function evoLabel(row) {
  if (row.method === "item") return `Use ${row.item}`;
  if (row.method === "trade") return row.item ? `Trade holding ${row.item}` : "Trade";
  if (row.method === "happiness") return `Happiness (${row.when})`;
  if (row.method === "stat") return `Level ${row.level}, ${row.compare}`;
  return row.method;
}

function obtainForMove(moveId) {
  const machine = Object.entries(DATA.machines).find(([, row]) => row.move === moveId);
  if (machine) return CrystalProgress.obtainLabel(PROGRESS, machine[0], checkpointId);
  if (PROGRESS.tutor && PROGRESS.tutor.moveIds.includes(moveId)) {
    return CrystalProgress.tutorLabel(PROGRESS, checkpointId);
  }
  return "";
}

function candidateMoves(species, level) {
  const ids = [];
  function add(id) {
    if (id && !ids.includes(id)) ids.push(id);
  }
  for (const row of species.learnset.levelUp) {
    if (row.level <= level) add(row.move);
  }
  for (const row of species.learnset.machine) add(row.move);
  for (const row of species.learnset.tutor) add(row.move);
  return ids;
}

function openMoveEditor(entry, index) {
  editIndex = index;
  const species = speciesOf(entry);
  const ids = candidateMoves(species, entry.level);
  const panel = $("sheetPanel");
  panel.innerHTML = `<h2>Slot ${index + 1}</h2>
    <p class="why">Level-up moves at or below this level, plus TMs, HMs, and the Crystal tutor.</p>
    <button class="move" data-pick="0"><div class="name">Leave empty</div></button>
    ${ids.map((id) => {
      const move = moveOf(id);
      const place = obtainForMove(id);
      return `<button class="move" data-pick="${id}"><div class="grow"><div class="name">${esc(move.name)}</div><div class="why">${esc(fmtMove(move))}</div>${place ? `<div class="where">${esc(place)}</div>` : ""}</div></button>`;
    }).join("")}`;
  $("sheet").classList.remove("hidden");
  panel.querySelectorAll("[data-pick]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const picked = Number(btn.dataset.pick);
      entry.moves[index] = picked || null;
      record(entry, { kind: "edited", moveId: picked || null });
      saveParty();
      closeSheet();
      renderDetail();
    });
  });
}

function closeSheet() {
  $("sheet").classList.add("hidden");
}

async function boot() {
  try {
    const [dataRes, evoRes, progRes, guideRes] = await Promise.all([
      fetch(DATA_URL), fetch(EVO_URL), fetch(PROG_URL), fetch(GUIDE_URL),
    ]);
    if (!dataRes.ok) throw new Error(`Could not load ${DATA_URL} (${dataRes.status})`);
    if (!evoRes.ok) throw new Error(`Could not load ${EVO_URL} (${evoRes.status})`);
    if (!progRes.ok) throw new Error(`Could not load ${PROG_URL} (${progRes.status})`);
    if (!guideRes.ok) throw new Error(`Could not load ${GUIDE_URL} (${guideRes.status})`);
    DATA = await dataRes.json();
    EVOS = (await evoRes.json()).bySpeciesId;
    PROGRESS = await progRes.json();
    GUIDE = await guideRes.json();
    loadProgress();
    MOVES = DATA.moves;
    SPECIES = DATA.species;
    SPECIES_BY_ID = new Map(SPECIES.map((species) => [species.id, species]));
    HM_MOVES = new Set(Object.values(DATA.machines).filter((machine) => machine.kind === "HM").map((machine) => machine.move));
  } catch (err) {
    const box = $("bootError");
    box.classList.remove("hidden");
    box.textContent = "Failed to load Crystal data. Serve this folder over HTTP so the JSON can be fetched. " + err.message;
    return;
  }
  party = loadRawParty().map((entry) => CrystalAdvisor.migrateEntry(entry, SPECIES_BY_ID.get(entry.speciesId)));
  saveParty();
  $("backBtn").addEventListener("click", () => {
    const entry = detailId ? entryById(detailId) : null;
    if (entry && entry.pending && entry.pending.length) return;
    setView("party");
  });
  document.querySelectorAll(".tab").forEach((btn) => {
    btn.addEventListener("click", () => setView(btn.dataset.view));
  });
  $("sheet").addEventListener("click", (ev) => {
    if (ev.target.closest("[data-close]") || ev.target.classList.contains("sheet-backdrop")) closeSheet();
  });
  setView("party");
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("./sw.js", { scope: "./" }).catch(() => {});
  }
}

boot();
