/* Playthrough checkpoints and the TM bag. Data is app/data/progress.json. */
(function (root) {
  "use strict";

  function indexOf(progress, id) {
    return progress.checkpoints.findIndex((row) => row.id === id);
  }

  function isReached(progress, currentId, neededId) {
    if (!neededId) return false;
    const current = indexOf(progress, currentId);
    const needed = indexOf(progress, neededId);
    return current >= 0 && needed >= 0 && current >= needed;
  }

  function checkpointName(progress, id) {
    const row = progress.checkpoints.find((item) => item.id === id);
    return row ? row.name : id;
  }

  function possession(progress, code, checkpointId, bag) {
    const info = progress.machines[code];
    if (!info || info.uses === "unavailable") return "missing";
    const override = bag && bag.overrides && bag.overrides[code];
    if (override === "missing" || override === "used" || override === "have") return override;
    if (!bag || bag.auto === false) return "missing";
    if (!isReached(progress, checkpointId, info.checkpoint)) return "missing";
    return "have";
  }

  function isRepeatable(progress, info, checkpointId) {
    if (!info) return false;
    if (info.uses === "repeatable" || info.uses === "reusable") return true;
    return !!(info.repeatableFrom && isReached(progress, checkpointId, info.repeatableFrom));
  }

  function learnableCodes(species) {
    return (species.learnset.machine || []).map((row) => row.machine);
  }

  function scoreDelta(advisor, species, moves, moveId, moveById, chart, hmMoveIds) {
    const advice = advisor.adviseLearn({
      species,
      moves,
      newMoveId: moveId,
      moveById,
      chart,
      hmMoveIds,
      upcoming: [],
    });
    const skip = advice.options[0].score;
    return { advice, delta: Math.round((advice.recommendation.score - skip) * 10) / 10 };
  }

  function placesOf(info) {
    if (!info) return [];
    if (Array.isArray(info.places) && info.places.length) return info.places.filter(Boolean);
    if (info.where) return [info.where];
    return [];
  }

  function obtainLabel(progress, code, checkpointId) {
    const info = progress.machines[code];
    if (!info) return "";
    const where = placesOf(info).join(" · ");
    if (!where) return "";
    if (info.uses === "unavailable" || !info.checkpoint) return where;
    if (isReached(progress, checkpointId, info.checkpoint)) return "Available · " + where;
    return "After " + checkpointName(progress, info.checkpoint) + " · " + where;
  }

  function tutorLabel(progress, checkpointId) {
    const tutor = progress.tutor;
    if (!tutor) return "";
    const where = [tutor.where, tutor.days.join(" and "), tutor.cost, tutor.limit].filter(Boolean).join(", ");
    if (isReached(progress, checkpointId, tutor.checkpoint)) return "Available · " + where;
    return "After " + checkpointName(progress, tutor.checkpoint) + " · " + where;
  }

  function suggestions(opts) {
    const { advisor, species, moves, party, checkpointId, bag, data, progress } = opts;
    const hmMoveIds = opts.hmMoveIds;
    const codes = learnableCodes(species);
    const teach = [];
    const later = [];
    const listed = [];
    for (const code of codes) {
      const info = progress.machines[code];
      const machine = data.machines[code];
      if (!info || !machine || info.uses === "unavailable") continue;
      const moveId = machine.move;
      if ((moves || []).includes(moveId)) continue;
      const state = possession(progress, code, checkpointId, bag);
      const repeatable = isRepeatable(progress, info, checkpointId);
      const row = {
        code,
        moveId,
        info,
        repeatable,
        hm: info.uses === "reusable",
        obtain: obtainLabel(progress, code, checkpointId),
        reached: isReached(progress, checkpointId, info.checkpoint),
      };
      listed.push(row);
      if (state === "used" && !repeatable) continue;
      if (state === "have") {
        const scored = scoreDelta(advisor, species, moves, moveId, data.moves, data.typeChart, hmMoveIds);
        if (scored.advice.recommendation.action === "skip") continue;
        row.advice = scored.advice;
        row.delta = scored.delta;
        if (!repeatable && party) {
          row.best = bestRecipient(opts, code, moveId);
        }
        teach.push(row);
      } else if (info.checkpoint && !isReached(progress, checkpointId, info.checkpoint)) {
        row.when = checkpointName(progress, info.checkpoint);
        later.push(row);
      }
    }
    teach.sort((a, b) => b.delta - a.delta);
    later.sort((a, b) => indexOf(progress, a.info.checkpoint) - indexOf(progress, b.info.checkpoint));
    listed.sort((a, b) => {
      if (a.reached !== b.reached) return a.reached ? -1 : 1;
      return (b.delta || 0) - (a.delta || 0);
    });
    const tutor = progress.tutor;
    const tutorOpen = isReached(progress, checkpointId, tutor.checkpoint);
    const tutorMoves = (species.learnset.tutor || [])
      .map((entry) => entry.move)
      .filter((id) => tutor && tutor.moveIds.includes(id))
      .map((moveId) => ({ moveId, obtain: tutorLabel(progress, checkpointId), reached: tutorOpen }));
    return { teach, later: later.slice(0, 3), listed, tutorOpen, tutor, tutorMoves };
  }

  function bestRecipient(opts, code, moveId) {
    const { advisor, party, data, hmMoveIds } = opts;
    let best = null;
    for (const entry of party || []) {
      const species = data.species.find((row) => row.id === entry.speciesId);
      if (!species) continue;
      if (!learnableCodes(species).includes(code)) continue;
      if ((entry.moves || []).includes(moveId)) continue;
      const scored = scoreDelta(advisor, species, entry.moves || [], moveId, data.moves, data.typeChart, hmMoveIds);
      if (scored.advice.recommendation.action === "skip") continue;
      if (!best || scored.delta > best.delta) {
        best = { speciesId: species.id, name: species.name, delta: scored.delta, reason: scored.advice.reason };
      }
    }
    return best;
  }

  function helpfulTypes(defenderTypes, chart) {
    const helpful = [];
    for (const attack of Object.keys(chart)) {
      let factor = 1;
      for (const defend of defenderTypes) {
        factor *= ((chart[attack] && chart[attack][defend]) || 100) / 100;
      }
      if (factor >= 2) helpful.push(attack);
    }
    return helpful;
  }

  function furthestCheckpoint(steps, progress, throughIndex) {
    let best = 0;
    let id = (progress.checkpoints[0] && progress.checkpoints[0].id) || "new-bark";
    const last = Math.min(throughIndex, (steps || []).length - 1);
    for (let i = 0; i <= last; i++) {
      const at = indexOf(progress, steps[i].progress);
      if (at > best) {
        best = at;
        id = steps[i].progress;
      }
    }
    return id;
  }

  function checkpointFromStep(steps, progress, stepIndex) {
    const list = steps || [];
    if (!list.length) return (progress.checkpoints[0] && progress.checkpoints[0].id) || "new-bark";
    const index = Math.max(0, Math.min(Number(stepIndex) || 0, list.length - 1));
    return list[index].progress || furthestCheckpoint(list, progress, index);
  }

  function guideStepIndexFromSaved(steps, progress, saved) {
    const list = steps || [];
    if (!list.length) return 0;
    const stepId = (saved && saved.stepId) || "";
    const savedIndex = list.findIndex((step) => step.id === stepId);
    if (savedIndex >= 0) return savedIndex;
    const checkpointId = (saved && saved.checkpointId) || "new-bark";
    const current = indexOf(progress, checkpointId);
    const exact = list.findIndex((step) => step.progress === checkpointId);
    if (exact >= 0) return exact;
    let fallback = 0;
    list.forEach((step, index) => {
      if (indexOf(progress, step.progress) <= current) fallback = index;
    });
    return fallback;
  }

  function applyGuideHere(steps, progress, stepIndex) {
    const list = steps || [];
    if (!list.length) {
      return { stepIndex: 0, stepId: "", checkpointId: "new-bark", finished: false };
    }
    const index = Math.max(0, Math.min(Number(stepIndex) || 0, list.length - 1));
    return {
      stepIndex: index,
      stepId: list[index].id,
      checkpointId: checkpointFromStep(list, progress, index),
      finished: false,
    };
  }

  function checkGuideStep(steps, progress, stepIndex, checked) {
    const list = steps || [];
    if (!list.length) {
      return { stepIndex: 0, stepId: "", checkpointId: "new-bark", finished: false };
    }
    const index = Math.max(0, Math.min(Number(stepIndex) || 0, list.length - 1));
    if (checked) {
      if (index >= list.length - 1) {
        const last = applyGuideHere(list, progress, list.length - 1);
        last.finished = true;
        return last;
      }
      return applyGuideHere(list, progress, index + 1);
    }
    return applyGuideHere(list, progress, index);
  }

  function isGuideStepDone(stepIndex, currentIndex, finished) {
    if (finished && stepIndex <= currentIndex) return true;
    return stepIndex < currentIndex;
  }

  root.CrystalProgress = {
    indexOf,
    isReached,
    checkpointName,
    possession,
    isRepeatable,
    placesOf,
    obtainLabel,
    tutorLabel,
    suggestions,
    bestRecipient,
    helpfulTypes,
    furthestCheckpoint,
    checkpointFromStep,
    guideStepIndexFromSaved,
    applyGuideHere,
    checkGuideStep,
    isGuideStepDone,
  };
})(typeof globalThis !== "undefined" ? globalThis : this);
