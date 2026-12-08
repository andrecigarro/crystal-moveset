import fs from "node:fs";
import vm from "node:vm";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const context = {};
context.globalThis = context;
vm.createContext(context);
vm.runInContext(fs.readFileSync(path.join(root, "app/progress.js"), "utf8"), context);
const Progress = context.CrystalProgress;
const data = JSON.parse(fs.readFileSync(path.join(root, "app/data/crystal.json"), "utf8"));
const progress = JSON.parse(fs.readFileSync(path.join(root, "app/data/progress.json"), "utf8"));
const guide = JSON.parse(fs.readFileSync(path.join(root, "app/data/guide.json"), "utf8"));

let failed = 0;
function check(name, cond, detail) {
  if (cond) console.log("ok  " + name);
  else {
    failed += 1;
    console.error("FAIL " + name + (detail ? " — " + detail : ""));
  }
}

const names = new Set(data.species.map((row) => row.key.replace(/-/g, "")));
function known(symbol) {
  return names.has(symbol.toLowerCase().replace(/_/g, ""));
}

check("guide has steps", guide.steps.length > 20, String(guide.steps.length));
const badges = progress.checkpoints.filter((row) => row.kind === "badge").map((row) => row.id);
check("16 badges exist", badges.length === 16);
for (const badge of badges) {
  check("badge " + badge + " is a guide step", guide.steps.some((step) => step.progress === badge));
}
const checkpointIds = new Set(progress.checkpoints.map((row) => row.id));
for (const step of guide.steps) {
  check(step.id + " has a next direction", typeof step.next === "string" && step.next.length > 0);
  check(step.id + " progress matches progress.json", checkpointIds.has(step.progress), step.progress);
  for (const map of step.maps) {
    for (const item of map.items) {
      check(step.id + " item " + item.name, item.name && item.kind && item.where && item.item);
    }
    for (const trainer of map.trainers) {
      check(step.id + " trainer " + trainer.id, trainer.team && trainer.team.length > 0, trainer.id);
      for (const mon of trainer.team) {
        check(trainer.id + " " + mon.symbol, mon.level > 0 && known(mon.symbol), mon.symbol);
      }
    }
    for (const mon of map.wild) {
      check(step.id + " wild " + mon.symbol, mon.min > 0 && mon.max >= mon.min && known(mon.symbol) && mon.time, mon.symbol);
    }
  }
}

const route30 = guide.steps.find((step) => step.id === "route-30");
const route30map = route30.maps.find((map) => map.id === "ROUTE_30");
check("Route 30 has the Antidote ball", route30map.items.some((item) => item.item === "ANTIDOTE" && item.kind === "ball"));
const falkner = guide.steps.find((step) => step.id === "zephyr").maps[0].trainers.find((trainer) => trainer.id === "FALKNER1");
check("Falkner's Pidgeotto is level 9", falkner.team.some((mon) => mon.symbol === "PIDGEOTTO" && mon.level === 9));
const pidgeotto = data.species.find((row) => row.key === "pidgeotto");
check("Fighting is not a clean answer to Pidgeotto", !Progress.helpfulTypes(pidgeotto.types, data.typeChart).includes("fighting"));
const whitney = guide.steps.find((step) => step.id === "plain").maps[0].trainers.find((trainer) => trainer.id === "WHITNEY1");
const miltank = whitney.team[whitney.team.length - 1];
check("Whitney's Miltank is level 20", miltank.symbol === "MILTANK" && miltank.level === 20);
const miltankTypes = data.species.find((row) => row.key === "miltank").types;
check("Fighting helps against Miltank", Progress.helpfulTypes(miltankTypes, data.typeChart).includes("fighting"));

if (failed) {
  console.error(failed + " failed");
  process.exit(1);
}
console.log("all guide checks passed", guide.steps.length, "steps");
