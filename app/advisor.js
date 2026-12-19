/* Crystal level-up advisor. Pure functions, no DOM.
   Rules follow pret/pokecrystal (see docs/SOURCES.md): FillMoves,
   LearnLevelMoves, and the battle level-up loop. */
(function (root) {
  "use strict";

  const UTILITY_KEYS = new Set([
    "thunder-wave", "toxic", "stun-spore", "sleep-powder", "spore", "hypnosis",
    "lovely-kiss", "sing", "confuse-ray", "glare", "rest", "sleep-talk",
    "recover", "soft-boiled", "milk-drink", "morning-sun", "synthesis", "moonlight",
    "reflect", "light-screen", "protect", "detect", "swords-dance", "agility",
    "curse", "belly-drum", "spikes", "mean-look", "spider-web", "heal-bell",
    "aromatherapy", "baton-pass", "encore", "leech-seed", "will-o-wisp",
  ]);
  const LEVEL_DAMAGE = new Set(["night-shade", "seismic-toss", "psywave"]);

  function expectedPower(move) {
    if (!move || move.category === "status") return 0;
    if (move.variablePower) return 40;
    if (LEVEL_DAMAGE.has(move.key)) return 50;
    if (move.power == null) return 0;
    const acc = move.accuracy == null ? 100 : move.accuracy;
    return move.power * (acc / 100);
  }

  function isStab(species, move) {
    return !!move && move.category !== "status" && species.types.includes(move.type);
  }

  function matchup(move, target, chart) {
    const row = (move && chart[move.type]) || {};
    const value = row[target];
    return value == null ? 100 : value;
  }

  /* Coverage is against the other damaging moves in the candidate set.
     Species typing is not offensive coverage: Steel on Magnemite does nothing
     here unless a Steel move is actually in the set.
     +2 for a new super-effective type, and +2 when the rest of the set is
     immune or resisted and this move hits that type at least neutrally. */
  function coverageDetail(move, others, chart) {
    const superEffective = [];
    const answersWall = [];
    if (!move || move.category === "status" || !move.type) {
      return { bonus: 0, superEffective, answersWall };
    }
    const damaging = (others || []).filter((other) => other && other.category !== "status" && other !== move);
    for (const target of Object.keys(chart)) {
      const mine = matchup(move, target, chart);
      if (!damaging.length) {
        if (mine >= 200) superEffective.push(target);
        continue;
      }
      const rest = Math.max(...damaging.map((other) => matchup(other, target, chart)));
      if (mine >= 200 && rest < 200) superEffective.push(target);
      if (rest <= 50 && mine >= 100) answersWall.push(target);
    }
    return { bonus: (superEffective.length + answersWall.length) * 2, superEffective, answersWall };
  }

  function scoreMove(species, move, chart, others) {
    if (!move) return 0;
    if (move.category === "status") return UTILITY_KEYS.has(move.key) ? 55 : 20;
    let power = expectedPower(move);
    if (isStab(species, move)) power *= 1.5;
    const prefersSpecial = (species.baseStats.spa || 0) >= (species.baseStats.atk || 0);
    if (move.category === "special" && prefersSpecial) power *= 1.08;
    if (move.category === "physical" && !prefersSpecial) power *= 1.08;
    return power + coverageDetail(move, others || [], chart).bonus * 8;
  }

  function superEffectiveTypes(move, chart) {
    if (!move || move.category === "status") return [];
    const row = chart[move.type] || {};
    return Object.keys(row).filter((target) => row[target] >= 200);
  }

  function coveredTypes(moves, chart) {
    const covered = new Set();
    for (const move of moves) {
      if (!move) continue;
      for (const target of superEffectiveTypes(move, chart)) covered.add(target);
    }
    return covered;
  }

  /* FillMoves: walk level-up moves with level <= current. A new move fills
     the first empty slot. When all four are full, shift the oldest out and
     put the new move last. Duplicate moves already in the set are skipped. */
  function defaultMoves(species, level) {
    const known = [];
    for (const entry of species.learnset.levelUp) {
      if (entry.level > level) break;
      if (known.includes(entry.move)) continue;
      if (known.length < 4) known.push(entry.move);
      else {
        known.shift();
        known.push(entry.move);
      }
    }
    while (known.length < 4) known.push(null);
    return known;
  }

  function movesAtExactLevel(species, level) {
    return species.learnset.levelUp.filter((entry) => entry.level === level).map((entry) => entry.move);
  }

  function levelEvolution(speciesId, evolutions) {
    const rows = (evolutions && evolutions[String(speciesId)]) || [];
    return rows.find((row) => row.method === "level") || null;
  }

  /* Battle level-up loop offers each exact-level move of the CURRENT species
     before EvolveAfterBattle. A level jump therefore learns every pre-evolution
     move in order, then offers evolution once at the destination level. */
  function planLevelUp(species, fromLevel, toLevel, evolutions) {
    const events = [];
    const known = new Set();
    for (let level = fromLevel + 1; level <= toLevel; level += 1) {
      for (const moveId of movesAtExactLevel(species, level)) {
        if (known.has(moveId)) continue;
        known.add(moveId);
        events.push({ kind: "learn", level, speciesId: species.id, moveId });
      }
    }
    const evo = levelEvolution(species.id, evolutions);
    if (evo && toLevel >= evo.level) {
      events.push({
        kind: "evolve",
        level: toLevel,
        speciesId: species.id,
        intoId: evo.into,
        method: "level",
        evoLevel: evo.level,
      });
    }
    return events;
  }

  /* After a successful evolution, LearnLevelMoves offers moves of the NEW
     species whose level byte equals the current level, unless already known. */
  function postEvolutionLearns(species, level, knownIds) {
    const known = new Set(knownIds.filter(Boolean));
    return movesAtExactLevel(species, level)
      .filter((moveId) => !known.has(moveId))
      .map((moveId) => ({ kind: "learn", level, speciesId: species.id, moveId, afterEvolution: true }));
  }

  function evolutionNotes(pre, next, level, moveById) {
    const notes = [];
    const nextByMove = new Map(next.learnset.levelUp.map((entry) => [entry.move, entry]));
    for (const entry of pre.learnset.levelUp) {
      if (entry.level <= level) continue;
      const move = moveById[entry.move];
      if (!move) continue;
      const other = nextByMove.get(entry.move);
      if (!other) {
        notes.push(`${pre.name} learns ${move.name} at level ${entry.level}. ${next.name} does not learn it by level-up. Evolving skips it.`);
      } else if (other.level > entry.level) {
        notes.push(`${move.name} is level ${entry.level} on ${pre.name} and level ${other.level} on ${next.name}. Evolving delays it.`);
      }
    }
    for (const entry of next.learnset.levelUp) {
      if (entry.level !== level) continue;
      const move = moveById[entry.move];
      if (!move) continue;
      notes.push(`${next.name} learns ${move.name} at this level. Crystal offers that learn after the evolution.`);
    }
    return notes;
  }

  function powerLabel(move) {
    if (!move || move.category === "status") return "no damage";
    if (move.variablePower) return "variable power";
    if (move.power == null) return "fixed damage";
    return String(move.power);
  }

  function uniqueAnswers(move, others, chart) {
    if (!move) return [];
    const rest = coveredTypes(others, chart);
    return superEffectiveTypes(move, chart).filter((target) => !rest.has(target));
  }

  function setScore(species, moveIds, moveById, chart) {
    const moves = moveIds.map((id) => (id ? moveById[id] : null)).filter(Boolean);
    const damaging = moves.filter((move) => move.category !== "status");
    return moves.reduce((total, move) => {
      const others = damaging.filter((other) => other !== move);
      return total + scoreMove(species, move, chart, others);
    }, 0);
  }

  /* Full-set picker. Same order as the original recommender (STAB, then a
     different attacking type, then utility, then the best remaining move).
     Coverage is rescored against the damaging moves already chosen. */
  function recommendSet(species, pool, chart) {
    const picked = [];
    function score(item) {
      const move = item.move;
      const others = picked.map((row) => row.move);
      let scoreValue = 0;
      const reasons = [];
      let cover = null;
      if (move.category === "status") {
        scoreValue = UTILITY_KEYS.has(move.key) ? 55 : 20;
        if (UTILITY_KEYS.has(move.key)) reasons.push("utility");
      } else {
        let power = expectedPower(move);
        if (isStab(species, move)) {
          power *= 1.5;
          reasons.push("STAB");
        }
        const prefersSpecial = (species.baseStats.spa || 0) >= (species.baseStats.atk || 0);
        if (move.category === "special" && prefersSpecial) power *= 1.08;
        if (move.category === "physical" && !prefersSpecial) power *= 1.08;
        cover = coverageDetail(move, others, chart);
        if (cover.bonus) reasons.push("coverage");
        scoreValue = power + cover.bonus * 8;
        if (item.source === "level-up") scoreValue += 3;
        if (item.source === "hm" && !isStab(species, move) && power < 80) {
          scoreValue -= 15;
          reasons.push("HM");
        }
      }
      return { ...item, score: scoreValue, reasons, cover };
    }
    function take(pred, force) {
      const ranked = pool.map(score).sort((a, b) => b.score - a.score);
      for (const item of ranked) {
        if (picked.find((row) => row.move.id === item.move.id)) continue;
        if (!pred(item)) continue;
        const typeTaken = picked.some((row) => row.move.category !== "status" && row.move.type === item.move.type);
        if (!force && item.move.category !== "status" && typeTaken && picked.length < 3) continue;
        picked.push(item);
        return item;
      }
      return null;
    }
    take((item) => item.move.category !== "status" && isStab(species, item.move), true);
    take((item) => item.move.category !== "status" && !isStab(species, item.move));
    const utility = take((item) => item.move.category === "status" && UTILITY_KEYS.has(item.move.key));
    if (!utility) take((item) => item.move.category !== "status");
    take(() => true, true);
    return { picked };
  }

  function adviseLearn(ctx) {
    const { species, moves, newMoveId, moveById, chart, hmMoveIds, upcoming } = ctx;
    const incoming = moveById[newMoveId];
    const current = moves.slice(0, 4);
    while (current.length < 4) current.push(null);
    const skipScore = setScore(species, current, moveById, chart);
    const options = [{
      action: "skip",
      index: null,
      replacedId: null,
      score: round(skipScore),
      hm: false,
      onlyAnswer: [],
    }];
    current.forEach((id, index) => {
      if (id === newMoveId) return;
      const next = current.slice();
      next[index] = newMoveId;
      const replaced = id ? moveById[id] : null;
      const kept = current
        .filter((moveId, slot) => moveId && slot !== index)
        .map((moveId) => moveById[moveId]);
      if (incoming) kept.push(incoming);
      options.push({
        action: id ? "replace" : "fill",
        index,
        replacedId: id,
        score: round(setScore(species, next, moveById, chart)),
        hm: !!(id && hmMoveIds && hmMoveIds.has(id)),
        onlyAnswer: replaced ? uniqueAnswers(replaced, kept, chart) : [],
      });
    });

    const sameType = options.filter((option) => {
      if (option.action !== "replace" || option.hm) return false;
      const old = moveById[option.replacedId];
      return old && incoming && old.category !== "status" && incoming.category !== "status"
        && old.type === incoming.type && expectedPower(incoming) > expectedPower(old);
    });
    let chosen = null;
    let reason = "";
    if (sameType.length) {
      sameType.sort((a, b) => expectedPower(moveById[a.replacedId]) - expectedPower(moveById[b.replacedId]));
      chosen = sameType[0];
      const old = moveById[chosen.replacedId];
      reason = `${incoming.name} replaces ${old.name}: same type, ${powerLabel(incoming)} vs ${powerLabel(old)} power`;
    } else {
      const legal = options.filter((option) => option.action !== "skip" && !option.hm && option.onlyAnswer.length === 0);
      legal.sort((a, b) => b.score - a.score);
      const best = legal[0];
      if (best && best.score > round(skipScore)) {
        chosen = best;
        if (best.action === "fill") reason = `${incoming.name} fills an empty moveslot.`;
        else {
          const old = moveById[best.replacedId];
          reason = `${incoming.name} replaces ${old.name}: the set scores ${best.score}, up from ${round(skipScore)}.`;
        }
      } else {
        chosen = options[0];
        reason = `Skip ${incoming.name}: it does not improve this set.`;
      }
    }

    const hmBlocked = options.some((option) => option.hm);
    return {
      moveId: newMoveId,
      recommendation: chosen,
      reason,
      skipWarning: "Skipping is permanent. Crystal has no Move Reminder.",
      hmNote: hmBlocked
        ? "An HM can't be forgotten in the learn prompt. The Move Deleter in Blackthorn City can delete it."
        : null,
      options,
      upcoming: upcoming || [],
    };
  }

  function round(value) {
    return Math.round(value * 10) / 10;
  }

  function upcomingMoves(species, level, limit) {
    const out = [];
    for (const entry of species.learnset.levelUp) {
      if (entry.level <= level) continue;
      out.push({ level: entry.level, moveId: entry.move });
      if (out.length >= (limit || 4)) break;
    }
    return out;
  }

  function otherEvolutions(speciesId, evolutions) {
    return ((evolutions && evolutions[String(speciesId)]) || []).filter((row) => row.method !== "level");
  }

  function migrateEntry(entry, species) {
    const next = {
      id: entry.id,
      speciesId: entry.speciesId,
      nickname: entry.nickname || "",
      level: entry.level,
      game: entry.game || "crystal",
      createdAt: entry.createdAt || new Date().toISOString(),
      history: Array.isArray(entry.history) ? entry.history : [],
      pending: Array.isArray(entry.pending) ? entry.pending : [],
      hmRole: entry.hmRole === "helper" || entry.hmRole === "no-hms" ? entry.hmRole : "main",
      schema: 2,
    };
    if (Array.isArray(entry.moves) && entry.moves.length) {
      next.moves = entry.moves.slice(0, 4);
      while (next.moves.length < 4) next.moves.push(null);
      return next;
    }
    const chosen = Array.isArray(entry.selectedMoves) ? entry.selectedMoves.filter((id) => id != null) : [];
    if (chosen.length) {
      next.moves = chosen.slice(0, 4);
      while (next.moves.length < 4) next.moves.push(null);
      return next;
    }
    next.moves = species ? defaultMoves(species, entry.level) : [null, null, null, null];
    return next;
  }

  root.CrystalAdvisor = {
    UTILITY_KEYS,
    expectedPower,
    coverageDetail,
    scoreMove,
    recommendSet,
    defaultMoves,
    movesAtExactLevel,
    planLevelUp,
    postEvolutionLearns,
    evolutionNotes,
    adviseLearn,
    upcomingMoves,
    levelEvolution,
    otherEvolutions,
    migrateEntry,
    powerLabel,
  };
})(typeof globalThis !== "undefined" ? globalThis : this);
