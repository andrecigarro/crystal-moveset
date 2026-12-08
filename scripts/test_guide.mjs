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
const guide = JSON.parse(fs.readFileSync(path.join(root, "app/data/walkthrough.json"), "utf8"));

let failed = 0;
function check(name, cond, detail) {
  if (cond) console.log("ok  " + name);
  else {
    failed += 1;
    console.error("FAIL " + name + (detail ? " — " + detail : ""));
  }
}

function species(asm) {
  const folded = asm.toLowerCase().replace(/_/g, "");
  return data.species.find((row) => row.key.replace(/-/g, "") === folded);
}

for (const id of progress.checkpoints.map((row) => row.id)) {
  check("guide has " + id, !!guide.byCheckpoint[id] && guide.byCheckpoint[id].steps.length > 0);
}
const falkner = guide.byCheckpoint.zephyr.battle;
check("Falkner's ace is Pidgeotto at 9", falkner.team[1].species === "PIDGEOTTO" && falkner.team[1].level === 9);
const pidgeotto = species("PIDGEOTTO");
const flyingHelp = Progress.helpfulTypes(pidgeotto.types, data.typeChart);
check("Fighting is not a clean answer to Pidgeotto", !flyingHelp.includes("fighting"), flyingHelp.join(","));
check("Rock helps against Pidgeotto", flyingHelp.includes("rock"));
const whitney = guide.byCheckpoint.plain.battle;
const miltank = species(whitney.team[whitney.team.length - 1].species);
check("Whitney's ace is Miltank at 20", whitney.team[1].level === 20 && miltank.key === "miltank");
check("Fighting helps against Miltank", Progress.helpfulTypes(miltank.types, data.typeChart).includes("fighting"));
for (const block of Object.values(guide.byCheckpoint)) {
  if (!block.battle) continue;
  for (const mon of block.battle.team) {
    check(block.battle.trainer + " " + mon.species + " resolves", !!species(mon.species));
  }
}
check("guide links out instead of embedding a full FAQ", guide.links.bulbapedia.includes("bulbapedia") && guide.links.gamefaqs.includes("gamefaqs"));

if (failed) {
  console.error(failed + " failed");
  process.exit(1);
}
console.log("all guide checks passed");
