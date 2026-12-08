import fs from "node:fs";
import vm from "node:vm";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const context = {};
context.globalThis = context;
vm.createContext(context);
vm.runInContext(fs.readFileSync(path.join(root, "app/advisor.js"), "utf8"), context);
const Advisor = context.CrystalAdvisor;
const data = JSON.parse(fs.readFileSync(path.join(root, "app/data/crystal.json"), "utf8"));
const evos = JSON.parse(fs.readFileSync(path.join(root, "app/data/evolutions.json"), "utf8")).bySpeciesId;

const speciesById = new Map(data.species.map((species) => [species.id, species]));
const moveById = data.moves;
const hmMoveIds = new Set(
  Object.values(data.machines).filter((machine) => machine.kind === "HM").map((machine) => machine.move)
);

function species(key) {
  return data.species.find((row) => row.key === key);
}
function moveId(name) {
  const move = Object.values(data.moves).find((row) => row.name === name);
  if (!move) throw new Error("missing move " + name);
  return move.id;
}
function names(ids) {
  return ids.map((id) => (id ? data.moves[String(id)].name : "—"));
}

let failed = 0;
function check(name, cond, detail) {
  if (cond) {
    console.log("ok  " + name);
  } else {
    failed += 1;
    console.error("FAIL " + name + (detail ? " — " + detail : ""));
  }
}

const cynda = species("cyndaquil");
const quil = species("quilava");
const tackle = moveId("Tackle");
const leer = moveId("Leer");
const smoke = moveId("Smokescreen");
const ember = moveId("Ember");
const quick = moveId("Quick Attack");
const wheel = moveId("Flame Wheel");

check(
  "level 5 Cyndaquil starts with Tackle and Leer",
  JSON.stringify(names(Advisor.defaultMoves(cynda, 5))) === JSON.stringify(["Tackle", "Leer", "—", "—"])
);
check(
  "level 12 keeps the four earliest moves",
  JSON.stringify(names(Advisor.defaultMoves(cynda, 12))) === JSON.stringify(["Tackle", "Leer", "Smokescreen", "Ember"])
);
check(
  "level 19 drops the oldest move",
  JSON.stringify(names(Advisor.defaultMoves(cynda, 19))) === JSON.stringify(["Leer", "Smokescreen", "Ember", "Quick Attack"])
);

const to14 = Advisor.planLevelUp(cynda, 5, 14, evos);
check(
  "level 5 to 14 queues Smokescreen, Ember, then evolution",
  to14.map((event) => event.kind + ":" + (event.moveId ? data.moves[String(event.moveId)].name : event.intoId)).join(",")
    === "learn:Smokescreen,learn:Ember,evolve:156",
  JSON.stringify(to14)
);

const jump = Advisor.planLevelUp(cynda, 11, 20, evos);
check(
  "a multi-level jump learns in order before evolution",
  jump.map((event) => event.kind === "learn" ? data.moves[String(event.moveId)].name + "@" + event.level : "evolve").join(",")
    === "Ember@12,Quick Attack@19,evolve"
);

const notes = Advisor.evolutionNotes(cynda, quil, 14, moveById);
check("evolving at 14 delays Quick Attack", notes.some((line) => line.includes("Quick Attack") && line.includes("19") && line.includes("21")));
check("evolving at 14 delays Flame Wheel", notes.some((line) => line.includes("Flame Wheel") && line.includes("27") && line.includes("31")));

const set = [tackle, leer, smoke, ember];
const advice = Advisor.adviseLearn({
  species: cynda,
  moves: set,
  newMoveId: wheel,
  moveById,
  chart: data.typeChart,
  hmMoveIds,
  upcoming: Advisor.upcomingMoves(cynda, 27, 4),
});
check(
  "Flame Wheel replaces Ember",
  advice.recommendation.action === "replace" && advice.recommendation.replacedId === ember,
  advice.reason
);
check(
  "reason cites same type and power",
  advice.reason.includes("Flame Wheel replaces Ember") && advice.reason.includes("60 vs 40"),
  advice.reason
);
check("skip warning mentions no Move Reminder", advice.skipWarning.includes("no Move Reminder"));
check("upcoming moves are listed", advice.upcoming.some((row) => row.moveId === moveId("Swift")));

const cut = moveId("Cut");
const hmAdvice = Advisor.adviseLearn({
  species: cynda,
  moves: [cut, leer, smoke, ember],
  newMoveId: quick,
  moveById,
  chart: data.typeChart,
  hmMoveIds,
  upcoming: [],
});
const hmOption = hmAdvice.options.find((option) => option.replacedId === cut);
check("Cut is flagged as an HM", hmOption && hmOption.hm === true);
check("the recommendation does not forget Cut", hmAdvice.recommendation.replacedId !== cut, hmAdvice.reason);

const afterEvo = Advisor.postEvolutionLearns(quil, 31, [tackle, leer, smoke, ember]);
check(
  "evolving at 31 offers Quilava's Flame Wheel when it is not known",
  afterEvo.length === 1 && afterEvo[0].moveId === wheel
);
const known = Advisor.postEvolutionLearns(quil, 31, [smoke, ember, quick, wheel]);
check("an already known evolution move is not offered again", known.length === 0);

const legacy = Advisor.migrateEntry({
  id: "old",
  speciesId: 155,
  nickname: "",
  level: 5,
  game: "crystal",
  selectedMoves: [],
  createdAt: "2026-01-01T00:00:00.000Z",
}, cynda);
check("empty legacy party gets the level-5 defaults", JSON.stringify(legacy.moves) === JSON.stringify([tackle, leer, null, null]));
const kept = Advisor.migrateEntry({
  id: "taught",
  speciesId: 155,
  level: 12,
  selectedMoves: [ember, smoke],
}, cynda);
check("legacy selected moves are kept", JSON.stringify(kept.moves) === JSON.stringify([ember, smoke, null, null]));

check("Quilava level evolution is 36", Advisor.levelEvolution(156, evos).level === 36);
check("species lookup still has Cyndaquil", speciesById.get(155).name === "Cyndaquil");

if (failed) {
  console.error(failed + " failed");
  process.exit(1);
}
console.log("all advisor checks passed");
