import fs from "node:fs";
import vm from "node:vm";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const context = {};
context.globalThis = context;
vm.createContext(context);
vm.runInContext(fs.readFileSync(path.join(root, "app/advisor.js"), "utf8"), context);
vm.runInContext(fs.readFileSync(path.join(root, "app/progress.js"), "utf8"), context);
const Advisor = context.CrystalAdvisor;
const data = JSON.parse(fs.readFileSync(path.join(root, "app/data/crystal.json"), "utf8"));
const evos = JSON.parse(fs.readFileSync(path.join(root, "app/data/evolutions.json"), "utf8")).bySpeciesId;
const chart = data.typeChart;

let failed = 0;
function check(name, cond, detail) {
  if (cond) console.log("ok  " + name);
  else {
    failed += 1;
    console.error("FAIL " + name + (detail ? " — " + detail : ""));
  }
}

function move(name) {
  const found = Object.values(data.moves).find((row) => row.name === name);
  if (!found) throw new Error("missing " + name);
  return found;
}
function species(key) {
  return data.species.find((row) => row.key === key);
}
function pool(mon, level) {
  const items = [];
  const seen = new Set();
  function add(id, source, extra) {
    if (seen.has(id)) return;
    const learned = moveById(id);
    if (!learned) return;
    seen.add(id);
    items.push({ move: learned, source, ...extra });
  }
  for (const entry of mon.learnset.levelUp) {
    if (entry.level <= level) add(entry.move, "level-up", { level: entry.level });
  }
  for (const entry of mon.learnset.machine) {
    const machine = data.machines[entry.machine] || { kind: entry.kind };
    add(entry.move, machine.kind === "HM" ? "hm" : "tm", { machine: entry.machine });
  }
  for (const entry of mon.learnset.tutor) add(entry.move, "tutor", {});
  return items;
}
function moveById(id) {
  return data.moves[String(id)];
}
function names(result) {
  return result.picked.map((row) => row.move.name);
}

const thunderbolt = move("Thunderbolt");
const thunder = move("Thunder");
const swift = move("Swift");
const rollout = move("Rollout");
const mag = species("magnemite");
const electricOnly = [thunderbolt, thunder].filter((row) => {
  const ids = new Set();
  for (const entry of mag.learnset.levelUp) ids.add(entry.move);
  for (const entry of mag.learnset.machine) ids.add(entry.move);
  for (const entry of mag.learnset.tutor) ids.add(entry.move);
  return ids.has(row.id) && row.type !== "steel";
});
const steelSe = new Set();
for (const row of electricOnly) {
  const others = electricOnly.filter((other) => other !== row);
  const detail = Advisor.coverageDetail(row, others, chart);
  for (const target of detail.superEffective) steelSe.add(target);
  for (const target of detail.answersWall) steelSe.add(target);
}
check("electric Magnemite moves are not Steel", electricOnly.every((row) => row.type !== "steel"));
check("that set gets no Steel-style Ice coverage", !steelSe.has("ice"), [...steelSe].join(","));
check("that set gets no Steel-style Rock coverage", !steelSe.has("rock"));

const swiftDetail = Advisor.coverageDetail(swift, [thunderbolt], chart);
const rolloutDetail = Advisor.coverageDetail(rollout, [thunderbolt], chart);
check("Swift is credited for hitting Ground", swiftDetail.answersWall.includes("ground"), swiftDetail.answersWall.join(","));
check("Rollout is not credited for Ground", !rolloutDetail.answersWall.includes("ground") && !rolloutDetail.superEffective.includes("ground"));

const cynda = species("cyndaquil");
const ember = move("Ember").id;
const wheel = move("Flame Wheel").id;
const advice = Advisor.adviseLearn({
  species: cynda,
  moves: [move("Tackle").id, move("Leer").id, move("Smokescreen").id, ember],
  newMoveId: wheel,
  moveById: data.moves,
  chart,
  hmMoveIds: new Set(),
  upcoming: [],
});
check(
  "Flame Wheel still replaces Ember",
  advice.recommendation.replacedId === ember && advice.reason.includes("60 vs 40"),
  advice.reason
);

const magSet = names(Advisor.recommendSet(mag, pool(mag, 25), chart));
const tonSet = names(Advisor.recommendSet(species("magneton"), pool(species("magneton"), 25), chart));
console.log("Magnemite 25:", magSet.join(", "));
console.log("Magneton 25:", tonSet.join(", "));
const magCover = Advisor.recommendSet(mag, pool(mag, 25), chart).picked.find((row) => row.move.name === magSet[1]);
if (magCover && magCover.cover) {
  console.log("slot2", magCover.move.name, "SE", magCover.cover.superEffective.join(","), "walls", magCover.cover.answersWall.join(","));
}

check("plan still queues evolution after learns", Advisor.planLevelUp(cynda, 5, 14, evos).at(-1).kind === "evolve");

if (failed) {
  console.error(failed + " failed");
  process.exit(1);
}
console.log("all coverage checks passed");
