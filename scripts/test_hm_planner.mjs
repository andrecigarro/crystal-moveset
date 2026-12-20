import fs from "node:fs";
import vm from "node:vm";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const context = {};
context.globalThis = context;
vm.createContext(context);
vm.runInContext(fs.readFileSync(path.join(root, "app/hm_planner.js"), "utf8"), context);
const Planner = context.CrystalHmPlanner;
const data = JSON.parse(fs.readFileSync(path.join(root, "app/data/crystal.json"), "utf8"));
const guide = JSON.parse(fs.readFileSync(path.join(root, "app/data/guide.json"), "utf8"));

let failed = 0;
function check(name, cond, detail) {
  if (cond) console.log("ok  " + name);
  else {
    failed += 1;
    console.error("FAIL " + name + (detail ? " — " + detail : ""));
  }
}

function species(key) {
  return data.species.find((row) => row.key === key);
}

function partyOf(keys, extras) {
  return keys.map((key, index) => Object.assign({
    id: "p" + index,
    speciesId: species(key).id,
    nickname: "",
    level: 10,
  }, extras || {}));
}

function cutMoveId() {
  return data.machines.HM01.move;
}

function fold(value) {
  return String(value || "").toLowerCase().replace(/[-_]/g, "");
}

function speciesFromWild(mon) {
  return data.species.find((row) => fold(row.key) === fold(mon.symbol) || fold(row.name) === fold(mon.species));
}

function learns(speciesRow, code) {
  return (speciesRow.learnset.machine || []).some((row) => row.machine === code);
}

function wildInStep(step) {
  return step.maps.flatMap((map) => map.wild || []);
}

function areaHasCatch(step, catchRow) {
  return wildInStep(step).some((mon) => {
    const row = speciesFromWild(mon);
    return row && row.id === catchRow.speciesId && mon.min <= catchRow.max && mon.max >= catchRow.min;
  });
}

const noCut = partyOf(["pidgey", "geodude"]);
const withCut = partyOf(["paras"], { hmRole: "helper" });
const ilexNoCut = Planner.planStep({ guide, data, party: noCut, stepId: "ilex" });
const ilexCut = Planner.planStep({ guide, data, party: withCut, stepId: "ilex" });

check("guide has 52 steps", guide.steps.length === 52, String(guide.steps.length));

const cutNo = ilexNoCut.callouts.find((row) => row.code === "HM01");
check("Ilex flags HM01 Cut uncovered without a Cut learner", cutNo && cutNo.covered === false, JSON.stringify(cutNo && { covered: cutNo.covered, lines: cutNo.lines }));
check("Ilex recommends Paras for Cut", !!(cutNo && cutNo.catches.some((row) => row.species === "Paras" && row.timeLabel === "any time")), cutNo && cutNo.lines.join(" | "));
check("Ilex recommends Oddish at night for Cut", !!(cutNo && cutNo.catches.some((row) => row.species === "Oddish" && row.timeLabel === "night")), cutNo && cutNo.lines.join(" | "));

const parasWild = wildInStep(guide.steps.find((step) => step.id === "ilex")).filter((mon) => mon.symbol === "PARAS");
const oddishWild = wildInStep(guide.steps.find((step) => step.id === "ilex")).filter((mon) => mon.symbol === "ODDISH");
check("guide.json lists Paras in Ilex at morning, day, and night", ["morning", "day", "night"].every((time) => parasWild.some((mon) => mon.time === time)));
check("guide.json lists Oddish in Ilex at night", oddishWild.some((mon) => mon.time === "night") && oddishWild.every((mon) => mon.time === "night" || mon.time === "surfing"));
check("crystal.json Paras learns HM01", learns(species("paras"), "HM01"));
check("crystal.json Oddish learns HM01", learns(species("oddish"), "HM01"));
check("crystal.json Pidgey does not learn HM01", !learns(species("pidgey"), "HM01"));
check("crystal.json Geodude does not learn HM01", !learns(species("geodude"), "HM01"));

const cutYes = ilexCut.callouts.find((row) => row.code === "HM01");
check("Ilex marks HM01 Cut covered by helper Paras", cutYes && cutYes.covered === true && cutYes.by.includes("Paras") && /Paras/.test(cutYes.line) && /can learn|learned/.test(cutYes.line), cutYes && cutYes.line);
check("Ilex with helper Paras does not warn to catch for Cut", !ilexCut.uncovered.some((row) => row.code === "HM01"));

const teddiursaMain = partyOf(["teddiursa"], { hmRole: "main" });
const ilexTeddiursaMain = Planner.planStep({ guide, data, party: teddiursaMain, stepId: "ilex" });
const cutTeddiursaMain = ilexTeddiursaMain.callouts.find((row) => row.code === "HM01");
check("crystal.json Teddiursa learns HM01", learns(species("teddiursa"), "HM01"));
check("Teddiursa main does not know Cut by default", !(teddiursaMain[0].moves || []).includes(cutMoveId()));
check("Ilex still flags Cut uncovered for main Teddiursa", cutTeddiursaMain && cutTeddiursaMain.covered === false, cutTeddiursaMain && cutTeddiursaMain.line);
check("Ilex still recommends Paras for Cut with main Teddiursa", !!(cutTeddiursaMain && cutTeddiursaMain.catches.some((row) => row.species === "Paras")), cutTeddiursaMain && (cutTeddiursaMain.lines || []).join(" | "));
check("Ilex still recommends Oddish for Cut with main Teddiursa", !!(cutTeddiursaMain && cutTeddiursaMain.catches.some((row) => row.species === "Oddish")), cutTeddiursaMain && (cutTeddiursaMain.lines || []).join(" | "));
check("Ilex notes Teddiursa can learn Cut", !!(cutTeddiursaMain && /Teddiursa can learn HM01 Cut/.test(cutTeddiursaMain.note || "")), cutTeddiursaMain && cutTeddiursaMain.note);
check("coverage strip does not treat main Teddiursa as Cut coverage", Planner.coverage({ data, party: teddiursaMain }).find((row) => row.code === "HM01").covered === false);

const teddiursaSkip = partyOf(["teddiursa"], { hmRole: "no-hms" });
const ilexTeddiursaSkip = Planner.planStep({ guide, data, party: teddiursaSkip, stepId: "ilex" });
const cutTeddiursaSkip = ilexTeddiursaSkip.callouts.find((row) => row.code === "HM01");
const teddiursaCover = Planner.coverage({ data, party: teddiursaSkip }).find((row) => row.code === "HM01");
check("no-hms Teddiursa is not listed for Cut", teddiursaCover.by.indexOf("Teddiursa") < 0 && !(teddiursaCover.soft || []).some((row) => row.name === "Teddiursa") && !(teddiursaCover.covering || []).some((row) => row.name === "Teddiursa"));
check("Ilex shows Cut uncovered with no-hms Teddiursa", cutTeddiursaSkip && cutTeddiursaSkip.covered === false);
check("Ilex recommends Paras with no-hms Teddiursa", !!(cutTeddiursaSkip && cutTeddiursaSkip.catches.some((row) => row.species === "Paras")));
check("Ilex recommends Oddish with no-hms Teddiursa", !!(cutTeddiursaSkip && cutTeddiursaSkip.catches.some((row) => row.species === "Oddish")));
check("no-hms Teddiursa is not named in the Cut note", !(cutTeddiursaSkip && /Teddiursa/.test(cutTeddiursaSkip.note || "")));

const parasLearned = partyOf(["paras"], { moves: [cutMoveId(), null, null, null] });
const ilexParasLearned = Planner.planStep({ guide, data, party: parasLearned, stepId: "ilex" });
const cutParasLearned = ilexParasLearned.callouts.find((row) => row.code === "HM01");
check("Ilex marks Cut learned by Paras", cutParasLearned && cutParasLearned.covered === true && /Paras \(learned\)/.test(cutParasLearned.line), cutParasLearned && cutParasLearned.line);
check("Ilex with learned Cut suppresses the Cut catch warning", !ilexParasLearned.uncovered.some((row) => row.code === "HM01"));

const legacyParty = partyOf(["teddiursa"]);
check("missing hmRole defaults to main", Planner.hmRoleOf(legacyParty[0]) === "main");
check("legacy Teddiursa still leaves Cut uncovered", Planner.coverage({ data, party: legacyParty }).find((row) => row.code === "HM01").covered === false);
check("legacy main Teddiursa still gets Ilex Cut catches", Planner.planStep({ guide, data, party: legacyParty, stepId: "ilex" }).uncovered.some((row) => row.code === "HM01" && row.catches.some((catchRow) => catchRow.species === "Paras")));

const coverNo = Planner.coverage({ data, party: noCut });
check("coverage strip lists 8 field moves", coverNo.length === 8);
check("Pidgey + Geodude leave Cut uncovered", coverNo.find((row) => row.code === "HM01").covered === false);
check("Pidgey covers Fly", coverNo.find((row) => row.code === "HM02").by.includes("Pidgey"));
check("Geodude covers Strength", coverNo.find((row) => row.code === "HM04").by.includes("Geodude"));

const ecruteakIndex = guide.steps.findIndex((step) => step.id === "ecruteak");
const emptyParty = [];
for (let i = 0; i <= ecruteakIndex; i++) {
  const plan = Planner.planStep({ guide, data, party: emptyParty, stepIndex: i });
  const surf = plan.callouts.find((row) => row.code === "HM03");
  if (!surf) continue;
  for (const rec of surf.catches) {
    check(
      guide.steps[i].id + " does not recommend surfing-only " + rec.species + " for Surf before Surf is obtained",
      rec.surfingOnly !== true,
      JSON.stringify(rec)
    );
  }
}

for (let i = 0; i < guide.steps.length; i++) {
  const step = guide.steps[i];
  const plan = Planner.planStep({ guide, data, party: emptyParty, stepIndex: i });
  for (const callout of plan.callouts) {
    for (const rec of callout.catches) {
      const area = guide.steps.find((row) => row.id === rec.stepId);
      check(step.id + " catch area " + rec.stepId + " exists", !!area, rec.stepId);
      check(
        step.id + " recommends " + rec.species + " from " + rec.stepId + " wild data",
        area && areaHasCatch(area, rec),
        JSON.stringify(rec)
      );
      const speciesRow = data.species.find((row) => row.id === rec.speciesId);
      check(
        rec.species + " learns " + callout.code,
        speciesRow && learns(speciesRow, callout.code),
        rec.codes && rec.codes.join(",")
      );
      for (const code of rec.codes) {
        check(rec.species + " listed field move " + code + " is real", speciesRow && learns(speciesRow, code));
      }
      if (callout.code === "HM03" && i <= ecruteakIndex) {
        check(step.id + " Surf rec " + rec.species + " is not surfing-only", rec.surfingOnly !== true);
      }
    }
  }
}

if (failed) {
  console.error(failed + " failed");
  process.exit(1);
}
console.log("all hm planner checks passed", guide.steps.length, "steps");
console.log("--- Ilex, no Cut learner ---");
console.log(ilexNoCut.showCatchBox ? "Catch for HMs" : "(no catch box)");
for (const row of ilexNoCut.uncovered) {
  console.log(row.label + " is uncovered" + (row.upcoming ? " coming up" : " needed here") + ".");
  for (const line of row.lines) console.log(line);
}
for (const row of ilexNoCut.covered) console.log(row.line);
console.log("--- Ilex, Paras helper ---");
console.log(ilexCut.showCatchBox ? "Catch for HMs" : "(no catch box)");
for (const row of ilexCut.uncovered) {
  console.log(row.label + " is uncovered" + (row.upcoming ? " coming up" : " needed here") + ".");
  if (row.note) console.log(row.note);
  for (const line of row.lines) console.log(line);
}
for (const row of ilexCut.covered) console.log(row.line);
console.log("--- Ilex, Teddiursa main ---");
console.log(ilexTeddiursaMain.showCatchBox ? "Catch for HMs" : "(no catch box)");
for (const row of ilexTeddiursaMain.uncovered) {
  console.log(row.label + " is uncovered" + (row.upcoming ? " coming up" : " needed here") + ".");
  if (row.note) console.log(row.note);
  for (const line of row.lines) console.log(line);
}
for (const row of ilexTeddiursaMain.covered) console.log(row.line);
console.log("--- Ilex, Teddiursa no-hms ---");
console.log(ilexTeddiursaSkip.showCatchBox ? "Catch for HMs" : "(no catch box)");
for (const row of ilexTeddiursaSkip.uncovered) {
  console.log(row.label + " is uncovered" + (row.upcoming ? " coming up" : " needed here") + ".");
  if (row.note) console.log(row.note);
  for (const line of row.lines) console.log(line);
}
for (const row of ilexTeddiursaSkip.covered) console.log(row.line);
