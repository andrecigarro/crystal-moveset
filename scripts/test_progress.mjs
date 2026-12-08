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
const Progress = context.CrystalProgress;
const data = JSON.parse(fs.readFileSync(path.join(root, "app/data/crystal.json"), "utf8"));
const progress = JSON.parse(fs.readFileSync(path.join(root, "app/data/progress.json"), "utf8"));

let failed = 0;
function check(name, cond, detail) {
  if (cond) console.log("ok  " + name);
  else {
    failed += 1;
    console.error("FAIL " + name + (detail ? " — " + detail : ""));
  }
}

const codes = Object.keys(data.machines);
for (const code of codes) {
  check(code + " is in the progress file", !!progress.machines[code]);
}
check("16 badges are in the checkpoint list", progress.checkpoints.filter((row) => row.kind === "badge").length === 16);

const sample = {
  HM05: "Sprout Tower",
  TM39: "Union Cave",
  TM31: "Falkner",
  TM45: "Whitney",
  HM03: "Dance Theatre",
  TM46: "Team Rocket HQ",
};
for (const [code, place] of Object.entries(sample)) {
  check(code + " location mentions " + place, progress.machines[code].where.includes(place), progress.machines[code].where);
}
check("both public lists are cited", progress.sources.some((url) => url.includes("bulbapedia")) && progress.sources.some((url) => url.includes("serebii")));
check("TM09 is not a Crystal pickup", progress.machines.TM09.uses === "unavailable");
check("Goldenrod punch TMs are repeatable", progress.machines.TM33.uses === "repeatable" && progress.machines.TM48.uses === "repeatable");
check("Headbutt shop opens at Ilex", progress.machines.TM02.checkpoint === "ilex" && progress.machines.TM02.uses === "repeatable");
check("Swift is single-use in Union Cave", progress.machines.TM39.uses === "single" && progress.machines.TM39.checkpoint === "route-32");

const bag = { auto: true, overrides: {} };
check("Swift is not in the bag at Violet", Progress.possession(progress, "TM39", "violet", bag) === "missing");
check("Swift is in the bag at Route 32", Progress.possession(progress, "TM39", "route-32", bag) === "have");
check("marking Swift used consumes it", Progress.possession(progress, "TM39", "route-32", { auto: true, overrides: { TM39: "used" } }) === "used");
check("Flash is reusable at Violet", Progress.possession(progress, "HM05", "violet", bag) === "have" && progress.machines.HM05.uses === "reusable");
check("tutor is closed before the Hall of Fame", Progress.isReached(progress, "victory-road", progress.tutor.checkpoint) === false);
check("tutor is open after the Hall of Fame", Progress.isReached(progress, "hall-of-fame", progress.tutor.checkpoint) === true);

const hm = new Set(Object.values(data.machines).filter((row) => row.kind === "HM").map((row) => row.move));
const learner = data.species.find((species) => species.learnset.machine.some((row) => row.machine === "TM39"));
const other = data.species.find((species) => species.id !== learner.id && !species.learnset.machine.some((row) => row.machine === "TM39"));
const result = Progress.suggestions({
  advisor: Advisor,
  species: learner,
  moves: [null, null, null, null],
  party: [
    { speciesId: learner.id, moves: [null, null, null, null] },
    { speciesId: other.id, moves: [null, null, null, null] },
  ],
  checkpointId: "route-32",
  bag,
  data,
  progress,
  hmMoveIds: hm,
});
const swift = result.teach.find((row) => row.code === "TM39");
check(learner.name + " is offered Swift at Route 32", !!swift, learner.name);
check("single-use Swift names a best recipient", swift && swift.best && swift.best.speciesId === learner.id, JSON.stringify(swift && swift.best));
check("Fire Blast is not offered before Goldenrod", !result.teach.some((row) => row.code === "TM38"));

if (failed) {
  console.error(failed + " failed");
  process.exit(1);
}
console.log("all progress checks passed");
