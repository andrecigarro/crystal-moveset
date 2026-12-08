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

  function suggestions(opts) {
    const { advisor, species, moves, party, checkpointId, bag, data, progress } = opts;
    const hmMoveIds = opts.hmMoveIds;
    const codes = learnableCodes(species);
    const teach = [];
    const later = [];
    for (const code of codes) {
      const info = progress.machines[code];
      const machine = data.machines[code];
      if (!info || !machine || info.uses === "unavailable") continue;
      const moveId = machine.move;
      if ((moves || []).includes(moveId)) continue;
      const state = possession(progress, code, checkpointId, bag);
      const repeatable = isRepeatable(progress, info, checkpointId);
      if (state === "used" && !repeatable) continue;
      const row = {
        code,
        moveId,
        info,
        repeatable,
        hm: info.uses === "reusable",
      };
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
    const tutor = progress.tutor;
    const tutorOpen = isReached(progress, checkpointId, tutor.checkpoint);
    return { teach, later: later.slice(0, 3), tutorOpen, tutor };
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

  root.CrystalProgress = {
    indexOf,
    isReached,
    checkpointName,
    possession,
    isRepeatable,
    suggestions,
    bestRecipient,
    helpfulTypes,
  };
})(typeof globalThis !== "undefined" ? globalThis : this);
