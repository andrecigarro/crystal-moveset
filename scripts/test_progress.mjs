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
function checkpointIndex(id) {
  return progress.checkpoints.findIndex((row) => row.id === id);
}
check("Glacier Badge comes after Team Rocket HQ", checkpointIndex("glacier") > checkpointIndex("rocket-hq"), checkpointIndex("rocket-hq") + " -> " + checkpointIndex("glacier"));
check("Glacier Badge comes before Radio Tower", checkpointIndex("glacier") < checkpointIndex("radio-tower"), checkpointIndex("glacier") + " -> " + checkpointIndex("radio-tower"));
check("Ice Path stays after Radio Tower", checkpointIndex("ice-path") > checkpointIndex("radio-tower"));
check("Icy Wind unlocks at the Glacier Badge", progress.machines.TM16.checkpoint === "glacier");
check("Sunny Day unlocks after the Radio Tower is cleared", progress.machines.TM11.checkpoint === "radio-tower");
check("Sleep Talk is a Radio Tower takeover pickup", progress.machines.TM35.checkpoint === "radio-tower");
check("Whirlpool is obtained in Team Rocket HQ", progress.machines.HM06.checkpoint === "rocket-hq");
check("Sunny Day is still locked at Mahogany Gym", Progress.possession(progress, "TM11", "glacier", { auto: true, overrides: {} }) === "missing");
check("Icy Wind is in the bag at Mahogany Gym", Progress.possession(progress, "TM16", "glacier", { auto: true, overrides: {} }) === "have");
check("Sunny Day is in the bag after Radio Tower", Progress.possession(progress, "TM11", "radio-tower", { auto: true, overrides: {} }) === "have");
check("Power Plant comes after Kanto arrival", checkpointIndex("power-plant") > checkpointIndex("kanto"));
check("Cascade Badge comes after the Power Plant", checkpointIndex("cascade") > checkpointIndex("power-plant"));
check("Lavender EXPN Card comes after the Cascade Badge", checkpointIndex("lavender") > checkpointIndex("cascade"));
check("Snorlax comes after Lavender", checkpointIndex("snorlax") > checkpointIndex("lavender"));
check("Boulder Badge comes after Snorlax", checkpointIndex("boulder") > checkpointIndex("snorlax"));
check("Zap Cannon unlocks at the Power Plant", progress.machines.TM07.checkpoint === "power-plant");
check("Dream Eater unlocks after Snorlax opens Viridian", progress.machines.TM42.checkpoint === "snorlax");
check("Zap Cannon is still locked on Kanto arrival", Progress.possession(progress, "TM07", "kanto", { auto: true, overrides: {} }) === "missing");
check("Zap Cannon is in the bag after the Power Plant", Progress.possession(progress, "TM07", "power-plant", { auto: true, overrides: {} }) === "have");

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

const tms = Object.keys(progress.machines).filter((code) => code.startsWith("TM"));
const hms = Object.keys(progress.machines).filter((code) => code.startsWith("HM"));
check("all 50 TMs are present", tms.length === 50, String(tms.length));
check("all 7 HMs are present", hms.length === 7, String(hms.length));
for (const code of [...tms, ...hms]) {
  const places = Progress.placesOf(progress.machines[code]);
  check(code + " has a location", places.length >= 1 && places.every((place) => place.trim()), JSON.stringify(places));
}
check("Headbutt lists the gift and the shop", Progress.placesOf(progress.machines.TM02).length === 2);
check("Steel Wing lists both places", Progress.placesOf(progress.machines.TM47).length === 2);

const atStore = Progress.obtainLabel(progress, "TM33", "goldenrod");
const beforeBadge = Progress.obtainLabel(progress, "TM45", "goldenrod");
check("available punch TM names the store", atStore.startsWith("Available · ") && atStore.includes("Goldenrod Dept. Store 5F"), atStore);
check("Whitney's TM stays after the badge with its prize", beforeBadge.startsWith("After Plain Badge · ") && beforeBadge.includes("Whitney"), beforeBadge);
const tutorEarly = Progress.tutorLabel(progress, "goldenrod");
check("tutor names the Game Corner before the Hall of Fame", tutorEarly.startsWith("After Hall of Fame · ") && tutorEarly.includes("Goldenrod Game Corner"), tutorEarly);

function show(key, checkpoint) {
  const mon = data.species.find((row) => row.key === key);
  const listed = Progress.suggestions({
    advisor: Advisor,
    species: mon,
    moves: [],
    party: [{ speciesId: mon.id, moves: [] }],
    checkpointId: checkpoint,
    bag: { auto: true, overrides: {} },
    data,
    progress,
    hmMoveIds: hm,
  });
  console.log("--- " + mon.name + " at " + checkpoint + " ---");
  for (const row of listed.listed.filter((item) => item.code === "TM33" || item.code === "TM45" || item.code === "TM02" || item.code === "HM05" || item.code === "TM38")) {
    console.log(row.code, data.moves[String(row.moveId)].name + ": " + row.obtain);
  }
  for (const row of listed.tutorMoves) {
    console.log("Tutor", data.moves[String(row.moveId)].name + ": " + row.obtain);
  }
}
show("cyndaquil", "goldenrod");
show("magnemite", "goldenrod");

const html = fs.readFileSync(path.join(root, "app/index.html"), "utf8");
const appJs = fs.readFileSync(path.join(root, "app/app.js"), "utf8");
check("Progress tab is removed from the nav", !/data-view="progress"/.test(html) && !/>Progress</.test(html));
check("standalone Progress view is removed", !/id="view-progress"/.test(html) && !/function renderProgress\(/.test(appJs));
check("TM / HM Bag stays available on Party", /TM \/ HM Bag/.test(appJs) && /data-bag=/.test(appJs) && /id="autoBag"/.test(appJs));

const guide = JSON.parse(fs.readFileSync(path.join(root, "app/data/guide.json"), "utf8"));
vm.runInContext(fs.readFileSync(path.join(root, "app/hm_planner.js"), "utf8"), context);
const Planner = context.CrystalHmPlanner;
const steps = guide.steps;
const ilexIndex = steps.findIndex((step) => step.id === "ilex");
const route34Index = steps.findIndex((step) => step.id === "route-34");
const goldenrodIndex = steps.findIndex((step) => step.id === "goldenrod");

const savedIlex = { checkpointId: "ilex", stepId: "ilex" };
check("saved Ilex checkpoint maps to the Ilex Forest step", Progress.guideStepIndexFromSaved(steps, progress, savedIlex) === ilexIndex);
check("saved Ilex checkpoint without a step id still maps to Ilex Forest", Progress.guideStepIndexFromSaved(steps, progress, { checkpointId: "ilex" }) === ilexIndex);
check("saved Route 34 step stays on Route 34", Progress.guideStepIndexFromSaved(steps, progress, { checkpointId: "ilex", stepId: "route-34" }) === route34Index);

const afterIlex = Progress.checkGuideStep(steps, progress, ilexIndex, true);
check("checking Ilex Forest moves to Route 34", afterIlex.stepId === "route-34" && afterIlex.stepIndex === route34Index, JSON.stringify(afterIlex));
check("checking Ilex Forest keeps the Ilex checkpoint", afterIlex.checkpointId === "ilex", afterIlex.checkpointId);
check("Cut stays available after checking Ilex", Progress.possession(progress, "HM01", afterIlex.checkpointId, bag) === "have");
check("Headbutt stays available after checking Ilex", Progress.possession(progress, "TM02", afterIlex.checkpointId, bag) === "have");
check("Sweet Scent stays available after checking Ilex", Progress.isReached(progress, afterIlex.checkpointId, progress.machines.TM12.checkpoint));

const afterRoute34 = Progress.checkGuideStep(steps, progress, route34Index, true);
check("checking Route 34 moves to Goldenrod City", afterRoute34.stepId === "goldenrod" && afterRoute34.checkpointId === "goldenrod", JSON.stringify(afterRoute34));
check("Goldenrod TMs unlock after Route 34 is checked", Progress.possession(progress, "TM04", afterRoute34.checkpointId, bag) === "have");
check("Fire Blast is still later than Goldenrod arrival", Progress.obtainLabel(progress, "TM38", afterRoute34.checkpointId).startsWith("Available · "));

const backToIlex = Progress.checkGuideStep(steps, progress, ilexIndex, false);
check("unchecking Ilex Forest returns to Ilex", backToIlex.stepId === "ilex" && backToIlex.checkpointId === "ilex", JSON.stringify(backToIlex));
check("Goldenrod TMs lock again after moving back to Ilex", Progress.possession(progress, "TM04", backToIlex.checkpointId, bag) === "missing");

const hereGoldenrod = Progress.applyGuideHere(steps, progress, goldenrodIndex);
check("I'm here on Goldenrod City sets the Goldenrod checkpoint", hereGoldenrod.checkpointId === "goldenrod" && hereGoldenrod.stepId === "goldenrod");

const party = [{ id: "p0", speciesId: data.species.find((row) => row.key === "pidgey").id, moves: [null, null, null, null] }];
const ilexPlan = Planner.planStep({ guide, data, party, stepIndex: ilexIndex });
const route34Plan = Planner.planStep({ guide, data, party, stepIndex: afterIlex.stepIndex });
check("HM planner follows the Guide step after Ilex is checked", ilexPlan.stepId === "ilex" && route34Plan.stepId === "route-34", ilexPlan.stepId + " -> " + route34Plan.stepId);
check("Ilex still asks for a Cut catcher", ilexPlan.uncovered.some((row) => row.code === "HM01"));

const oldRod = steps.find((step) => step.id === "route-32");
check("Old Rod stays reached at Ilex", Progress.isReached(progress, "ilex", oldRod.progress));
check("Good Rod is still ahead at Ilex", !Progress.isReached(progress, afterIlex.checkpointId, "olivine"));
check("Good Rod unlocks at Olivine", Progress.isReached(progress, "olivine", "olivine"));

const cynda = data.species.find((row) => row.key === "cyndaquil");
const atIlex = Progress.suggestions({
  advisor: Advisor,
  species: cynda,
  moves: [null, null, null, null],
  party: [{ speciesId: cynda.id, moves: [null, null, null, null] }],
  checkpointId: "ilex",
  bag,
  data,
  progress,
  hmMoveIds: hm,
});
const atGoldenrod = Progress.suggestions({
  advisor: Advisor,
  species: cynda,
  moves: [null, null, null, null],
  party: [{ speciesId: cynda.id, moves: [null, null, null, null] }],
  checkpointId: afterRoute34.checkpointId,
  bag,
  data,
  progress,
  hmMoveIds: hm,
});
check("advisor hides Goldenrod TMs at Ilex", !atIlex.teach.some((row) => row.code === "TM04" || row.code === "TM38"));
check("advisor offers Goldenrod TMs after Route 34", atGoldenrod.listed.some((row) => row.code === "TM38" && row.reached));

function progressCheckpointIndex(id) {
  return progress.checkpoints.findIndex((row) => row.id === id);
}
for (let i = 1; i < steps.length; i++) {
  check(
    steps[i].id + " checkpoint is not earlier than " + steps[i - 1].id,
    progressCheckpointIndex(steps[i].progress) >= progressCheckpointIndex(steps[i - 1].progress),
    steps[i - 1].progress + " -> " + steps[i].progress
  );
}
for (let i = 0; i < steps.length - 1; i++) {
  const done = Progress.checkGuideStep(steps, progress, i, true);
  check("Mark done on " + steps[i].id + " advances to " + steps[i + 1].id, done.stepIndex === i + 1 && done.stepId === steps[i + 1].id, JSON.stringify(done));
}
for (let i = 0; i < steps.length; i++) {
  const here = Progress.applyGuideHere(steps, progress, i);
  check("I'm here on " + steps[i].id + " sets the active step", here.stepIndex === i && here.stepId === steps[i].id, JSON.stringify(here));
  const stayed = Progress.guideStepIndexFromSaved(steps, progress, { checkpointId: here.checkpointId, stepId: here.stepId });
  check("saved I'm here on " + steps[i].id + " stays on that step", stayed === i, String(stayed));
}

if (failed) {
  console.error(failed + " failed");
  process.exit(1);
}
console.log("all progress checks passed");
