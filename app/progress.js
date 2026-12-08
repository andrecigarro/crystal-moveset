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
  };
})(typeof globalThis !== "undefined" ? globalThis : this);
