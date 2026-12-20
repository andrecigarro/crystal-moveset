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

const leaders = {
  zephyr: "FALKNER1", hive: "BUGSY1", plain: "WHITNEY1", fog: "MORTY1",
  storm: "CHUCK1", mineral: "JASMINE1", glacier: "PRYCE1", rising: "CLAIR1",
  boulder: "BROCK1", cascade: "MISTY1", thunder: "LT_SURGE1", rainbow: "ERIKA1",
  soul: "JANINE1", marsh: "SABRINA1", volcano: "BLAINE1", earth: "BLUE1",
};
for (const [badge, id] of Object.entries(leaders)) {
  const home = guide.steps.find((step) => step.progress === badge && step.maps.some((map) => map.trainers.some((trainer) => trainer.id === id)));
  check(id + " is on the " + badge + " step", !!home, home && home.id);
}
const joey = route30map.trainers.find((trainer) => trainer.id === "JOEY1");
check("Joey is Youngster Joey", joey && joey.name === "Youngster Joey", joey && joey.name);
const mr = route30.maps.flatMap((map) => map.npcs).find((npc) => npc.name === "Mr. Pokémon");
check("Mr. Pokémon is named", !!mr);
check("Mr. Pokémon's gifts name his house", mr && /house/i.test(mr.where) && !/^toward the/.test(mr.where), mr && mr.where);
check("Mystery Egg is the story gift", mr.gifts.some((gift) => gift.item === "MYSTERY_EGG" && !gift.when));
check("Exp. Share needs the Red Scale", mr.gifts.some((gift) => gift.item === "EXP_SHARE" && /red scale/i.test(gift.when)));
check("HP Up is not a ground item", !route30.maps.some((map) => map.items.some((item) => item.item === "HP_UP")));
check("HP Up is a later phone gift", joey.gifts.some((gift) => gift.item === "HP_UP" && /phone/i.test(gift.when)));
const cherry = guide.steps.find((step) => step.id === "cherrygrove");
const gent = cherry.maps.flatMap((map) => map.npcs).find((npc) => npc.name === "Guide Gent");
check("Guide Gent gives the Map Card", gent && /map card/i.test(gent.line));
const elm = guide.steps.find((step) => step.id === "new-bark").maps.flatMap((map) => map.npcs).find((npc) => npc.name === "Prof. Elm");
check("Prof. Elm is in New Bark", !!elm && /cyndaquil/i.test(elm.line));
const elder = guide.steps.find((step) => step.id === "sprout-tower").maps.flatMap((map) => map.npcs).find((npc) => /elder/i.test(npc.name));
check("Sprout Tower elder gives Flash", elder && /flash/i.test(elder.line));
const kurt = guide.steps.find((step) => step.id === "azalea").maps.flatMap((map) => map.npcs).find((npc) => npc.name === "Kurt");
check("Kurt is in Azalea", !!kurt);

function rodHit(item) {
  for (const step of guide.steps) {
    for (const map of step.maps) {
      for (const npc of map.npcs) {
        if ((npc.gifts || []).some((gift) => gift.item === item)) return { step, map, npc };
      }
    }
  }
  return null;
}
const rods = [
  ["OLD_ROD", "route-32", "ROUTE_32_POKECENTER_1F"],
  ["GOOD_ROD", "olivine", "OLIVINE_GOOD_ROD_HOUSE"],
  ["SUPER_ROD", "lavender", "ROUTE_12_SUPER_ROD_HOUSE"],
];
for (const [item, stepId, mapId] of rods) {
  const hit = rodHit(item);
  check(item + " appears in guide.json", !!hit, hit && hit.map.id);
  check(item + " is on the " + stepId + " step", hit && hit.step.id === stepId, hit && hit.step.id);
  check(item + " is on map " + mapId, hit && hit.map.id === mapId, hit && hit.map.id);
  check(item + " NPC name is readable", hit && hit.npc.name === "Fishing Guru", hit && hit.npc.name);
  check(item + " NPC name is not concatenated", hit && !/1FFishing|Pokecenter1F|[A-Za-z]{2,}\d/.test(hit.npc.name), hit && hit.npc.name);
  check(item + " has a step entry", hit && hit.step.id && hit.step.title && hit.step.maps.length > 0);
  check(item + " walkthrough names the rod", hit && hit.step.walk.some((row) => row.text.includes(hit.npc.gifts.find((gift) => gift.item === item).name)), hit && hit.step.id);
}

for (const step of guide.steps) {
  check(step.id + " walk reaches its exit", step.reachedExit === true && step.walk && step.walk.length > 0);
  const trainers = new Set(step.maps.flatMap((map) => map.trainers.map((trainer) => trainer.class + ":" + trainer.id)));
  const items = new Set(step.maps.flatMap((map) => map.items.map((item) => item.item)));
  for (const row of step.walk) {
    if (!row.ref) continue;
    if (row.ref.type === "trainer") {
      check(step.id + " walk trainer " + row.ref.id, trainers.has(row.ref.class + ":" + row.ref.id));
    }
    if (row.ref.type === "item") {
      check(step.id + " walk item " + row.ref.item, items.has(row.ref.item), row.ref.item);
    }
  }
}
for (const id of ["route-30", "sprout-tower", "union-cave", "ice-path"]) {
  const step = guide.steps.find((row) => row.id === id);
  check(id + " has a real path", step.walk.length > 5 && step.walk.some((row) => /Leave|Head back|Ladder|Hole|Continue|Exit/.test(row.text)));
}
for (const step of guide.steps) {
  check(step.id + " reaches its goal", step.goalReached === true);
  check(step.id + " has no Stop here line", step.walk.every((row) => !/Stop here/.test(row.text)));
  check(step.id + " has no '1 steps'", step.walk.every((row) => !/\b1 steps\b/.test(row.text)));
}
const sprout = guide.steps.find((step) => step.id === "sprout-tower");
const sproutMain = sprout.walk.filter((row) => !row.optional).map((row) => row.text);
const liLine = sproutMain.filter((text) => /Sage Li/.test(text)).pop();
check("Sprout Tower ends at Sage Li", /Sage Li is here/.test(liLine) && /HM Flash/.test(liLine), liLine);
check("Sage Li is not called off the path", !/off the path/.test(liLine || ""));
const union = guide.steps.find((step) => step.id === "union-cave");
const unionMain = union.walk.filter((row) => !row.optional).map((row) => row.text).join("\n");
check("Union Cave story path stays on 1F", !/B1F|B2F/.test(unionMain));
check("Union Cave B2F is a later Surf detour", union.walk.some((row) => row.optional && /B2F/.test(row.text) && /Surf/.test(row.text)));
const ice = guide.steps.find((step) => step.id === "ice-path");
check("Ice Path leaves toward Blackthorn", ice.walk.some((row) => /Blackthorn/.test(row.text)));
const iceMain = ice.walk.filter((row) => !row.optional).map((row) => row.text).join("\n");
check("Ice Path story visits B1F, B2F, and B3F", /B1F/.test(iceMain) && /B2F/.test(iceMain) && /B3F/.test(iceMain));
check("Ice Path story picks up HM Waterfall", /HM Waterfall/.test(iceMain));
check("Ice Path picks up Waterfall before the lower floors", iceMain.indexOf("HM Waterfall") >= 0 && iceMain.indexOf("HM Waterfall") < iceMain.indexOf("B1F"));
check("Ice Path does not defer Waterfall inside the same step", ice.walk.every((row) => !/Come back later with Waterfall/.test(row.text)));
const well = guide.steps.find((step) => step.id === "slowpoke-well");
check("Slowpoke Well finishes on the Rocket grunt", well.walk.some((row) => /finishes the step/.test(row.text) && /Rocket/.test(row.text)));
const ilex = guide.steps.find((step) => step.id === "ilex");
const ilexText = ilex.walk.map((row) => row.text).join("\n");
const cutGift = ilexText.indexOf("HM Cut");
const cutTree = ilexText.indexOf("Cut the tree");
check("Ilex gives HM Cut before the tree", cutGift >= 0 && cutTree > cutGift, String(cutGift) + " " + String(cutTree));
const victory = guide.steps.find((step) => step.id === "victory-road");
const victoryText = victory.walk.map((row) => row.text).join("\n");
check("Victory Road enters the cave and leaves toward Route 23", /Victory Road/.test(victoryText) && /Route 23/.test(victoryText));
const rivalSteps = guide.steps.filter((step) => step.maps.some((map) => map.trainers.some((trainer) => trainer.class === "RIVAL1" || trainer.class === "RIVAL2")));
for (const step of rivalSteps) {
  const starters = new Set(step.maps.flatMap((map) => map.trainers.filter((trainer) => trainer.class === "RIVAL1" || trainer.class === "RIVAL2").map((trainer) => trainer.starter)));
  check(step.id + " rival has three starters", ["Chikorita", "Cyndaquil", "Totodile"].every((name) => starters.has(name)), [...starters].join(","));
}

const html = fs.readFileSync(path.join(root, "app/index.html"), "utf8");
const appJs = fs.readFileSync(path.join(root, "app/app.js"), "utf8");
check("Progress tab is gone from Guide navigation", !html.includes('data-view="progress"') && html.includes('data-view="guide"'));
check("Guide steps have a done checkbox", appJs.includes("data-step-check") && appJs.includes("Mark done") && appJs.includes("I'm here"));
check("switching to Guide scrolls to the current step", /name === "guide"[\s\S]*scrollGuideToCurrent\(\)/.test(appJs));
check("scroll targets the current Guide step under the sticky header", appJs.includes('document.getElementById("step-" + stepId)') && appJs.includes("scrollIntoView"));
check("completed Guide steps stay collapsed by default", appJs.includes('index === here ? "open" : ""') && appJs.includes("isGuideStepDone"));
check("switching to Party or Add resets scroll to the top", appJs.includes("function resetViewScroll()") && /if \(name !== "guide"\) resetViewScroll\(\)/.test(appJs) && appJs.includes("window.scrollTo(0, 0)"));
check("Add search focus does not pull the page down", appJs.includes("search.focus({ preventScroll: true })"));

const ilexIndex = guide.steps.findIndex((step) => step.id === "ilex");
check("legacy Ilex save opens Ilex Forest", Progress.guideStepIndexFromSaved(guide.steps, progress, { checkpointId: "ilex", stepId: "ilex" }) === ilexIndex);
check("legacy Ilex save without stepId opens Ilex Forest", Progress.guideStepIndexFromSaved(guide.steps, progress, { checkpointId: "ilex" }) === ilexIndex);
const checked = Progress.checkGuideStep(guide.steps, progress, ilexIndex, true);
check("checking Ilex Forest makes Route 34 current", checked.stepId === "route-34");
check("steps before the current Guide step count as done", Progress.isGuideStepDone(ilexIndex, checked.stepIndex, false) === true);
check("the current Guide step is not done yet", Progress.isGuideStepDone(checked.stepIndex, checked.stepIndex, false) === false);
const unchecked = Progress.checkGuideStep(guide.steps, progress, ilexIndex, false);
check("unchecking Ilex Forest restores Ilex as current", unchecked.stepId === "ilex" && unchecked.checkpointId === "ilex");

function checkpointIndex(id) {
  return progress.checkpoints.findIndex((row) => row.id === id);
}
check("guide has 52 steps", guide.steps.length === 52, String(guide.steps.length));
for (let i = 0; i < guide.steps.length; i++) {
  const step = guide.steps[i];
  check(step.id + " progress is a checkpoint", checkpointIndex(step.progress) >= 0, step.progress);
  if (i === 0) continue;
  check(
    step.id + " checkpoint is not earlier than " + guide.steps[i - 1].id,
    checkpointIndex(step.progress) >= checkpointIndex(guide.steps[i - 1].progress),
    guide.steps[i - 1].progress + " -> " + step.progress
  );
}
check("National Park stays at or after Plain Badge", guide.steps.find((step) => step.id === "national-park").progress === "plain");
check("Route 42 stays at or after Mineral Badge", guide.steps.find((step) => step.id === "route-42").progress === "mineral");
const rocketHqStep = guide.steps.findIndex((step) => step.id === "rocket-hq");
const glacierStep = guide.steps.findIndex((step) => step.id === "glacier");
const radioTowerStep = guide.steps.findIndex((step) => step.id === "radio-tower");
check("Mahogany Gym comes after Team Rocket HQ", glacierStep > rocketHqStep, rocketHqStep + " -> " + glacierStep);
check("Mahogany Gym comes before Radio Tower", glacierStep < radioTowerStep, glacierStep + " -> " + radioTowerStep);
check("Ice Path stays after Radio Tower", guide.steps.findIndex((step) => step.id === "ice-path") > radioTowerStep);
const powerPlantStep = guide.steps.findIndex((step) => step.id === "power-plant");
const cascadeStep = guide.steps.findIndex((step) => step.id === "cascade");
const lavenderStep = guide.steps.findIndex((step) => step.id === "lavender");
const snorlaxStep = guide.steps.findIndex((step) => step.id === "snorlax");
const boulderStep = guide.steps.findIndex((step) => step.id === "boulder");
const volcanoStep = guide.steps.findIndex((step) => step.id === "volcano");
const earthStep = guide.steps.findIndex((step) => step.id === "earth");
const mtSilverStep = guide.steps.findIndex((step) => step.id === "mt-silver");
check("Power Plant and Machine Part come before Lavender EXPN Card", powerPlantStep >= 0 && powerPlantStep < lavenderStep, powerPlantStep + " -> " + lavenderStep);
check("Power Plant and Machine Part come before Snorlax and Diglett's Cave", powerPlantStep < snorlaxStep, powerPlantStep + " -> " + snorlaxStep);
check("Cerulean Gym comes after the Machine Part and before Lavender", cascadeStep > powerPlantStep && cascadeStep < lavenderStep, cascadeStep + "");
check("Lavender EXPN Card comes before Snorlax and Diglett's Cave", lavenderStep < snorlaxStep, lavenderStep + " -> " + snorlaxStep);
check("Pewter Gym comes after Snorlax opens Diglett's Cave", boulderStep > snorlaxStep, snorlaxStep + " -> " + boulderStep);
check("Cinnabar comes before Viridian Gym", volcanoStep < earthStep, volcanoStep + " -> " + earthStep);
check("Mt. Silver stays after Viridian Gym", mtSilverStep > earthStep, earthStep + " -> " + mtSilverStep);
check("legacy kanto checkpoint without stepId still opens S.S. Aqua and Vermilion", Progress.guideStepIndexFromSaved(guide.steps, progress, { checkpointId: "kanto" }) === guide.steps.findIndex((step) => step.id === "kanto-arrival"));
check("legacy cascade checkpoint without stepId still opens Cerulean Gym", Progress.guideStepIndexFromSaved(guide.steps, progress, { checkpointId: "cascade" }) === cascadeStep);
check("legacy boulder checkpoint without stepId still opens Pewter Gym", Progress.guideStepIndexFromSaved(guide.steps, progress, { checkpointId: "boulder" }) === boulderStep);

for (let i = 0; i < guide.steps.length - 1; i++) {
  const done = Progress.checkGuideStep(guide.steps, progress, i, true);
  check("Mark done on " + guide.steps[i].id + " advances to " + guide.steps[i + 1].id, done.stepIndex === i + 1 && done.stepId === guide.steps[i + 1].id, JSON.stringify(done));
  const stayed = Progress.guideStepIndexFromSaved(guide.steps, progress, { checkpointId: done.checkpointId, stepId: done.stepId });
  check("saved step after Mark done on " + guide.steps[i].id + " stays on " + guide.steps[i + 1].id, stayed === i + 1, String(stayed));
}
const mineralIndex = guide.steps.findIndex((step) => step.id === "mineral");
const route42Index = guide.steps.findIndex((step) => step.id === "route-42");
const plainIndex = guide.steps.findIndex((step) => step.id === "plain");
const parkIndex = guide.steps.findIndex((step) => step.id === "national-park");
check("Mark done on Olivine Gym advances to Route 42 and Mt. Mortar", Progress.checkGuideStep(guide.steps, progress, mineralIndex, true).stepId === "route-42");
check("Mark done on Goldenrod Gym advances to National Park", Progress.checkGuideStep(guide.steps, progress, plainIndex, true).stepId === "national-park");

for (let i = 0; i < guide.steps.length; i++) {
  const here = Progress.applyGuideHere(guide.steps, progress, i);
  check("I'm here on " + guide.steps[i].id + " sets the active step", here.stepIndex === i && here.stepId === guide.steps[i].id, JSON.stringify(here));
  const stayed = Progress.guideStepIndexFromSaved(guide.steps, progress, { checkpointId: here.checkpointId, stepId: here.stepId });
  check("saved I'm here on " + guide.steps[i].id + " stays on that step", stayed === i, String(stayed));
}
check("I'm here on Route 42 and Mt. Mortar stays on Route 42", Progress.applyGuideHere(guide.steps, progress, route42Index).stepId === "route-42");
check("I'm here on National Park stays on National Park", Progress.applyGuideHere(guide.steps, progress, parkIndex).stepId === "national-park");
check("legacy mineral checkpoint without stepId still opens Olivine Gym", Progress.guideStepIndexFromSaved(guide.steps, progress, { checkpointId: "mineral" }) === mineralIndex);
check("saved Route 42 step wins even if checkpoint is mineral", Progress.guideStepIndexFromSaved(guide.steps, progress, { checkpointId: "mineral", stepId: "route-42" }) === route42Index);

if (failed) {
  console.error(failed + " failed");
  process.exit(1);
}
console.log("all guide checks passed", guide.steps.length, "steps");
