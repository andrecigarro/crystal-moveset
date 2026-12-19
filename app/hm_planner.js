/* Party-aware HM / Rock Smash catch planner. Pure functions, no DOM.
   Learnsets come from crystal.json; wild encounters come from guide.json. */
(function (root) {
  "use strict";

  const FIELD_MOVES = [
    { code: "HM01", short: "Cut", needId: "ilex", obtainId: "ilex" },
    { code: "HM02", short: "Fly", needId: "cianwood", obtainId: "cianwood", optional: true },
    { code: "HM03", short: "Surf", needId: "olivine", obtainId: "ecruteak", usableId: "fog" },
    { code: "HM04", short: "Strength", needId: "cianwood", obtainId: "olivine" },
    { code: "HM05", short: "Flash", needId: "sprout-tower", obtainId: "sprout-tower", optional: true,
      windows: ["route-31", "violet", "sprout-tower", "union-cave", "boulder"] },
    { code: "HM06", short: "Whirlpool", needId: "rising", obtainId: "rocket-hq" },
    { code: "HM07", short: "Waterfall", needId: "route-26", obtainId: "ice-path" },
    { code: "TM08", short: "Rock Smash", needId: "ecruteak", obtainId: "route-36" },
  ];

  const LOOKAHEAD = 5;
  const LAND_TIMES = ["morning", "day", "night"];
  const UTILITY_CODES = { HM01: true, HM05: true, HM06: true, TM08: true };
  const HM_ROLES = ["main", "helper", "no-hms"];

  function hmRoleOf(entry) {
    const role = entry && entry.hmRole;
    return role === "helper" || role === "no-hms" ? role : "main";
  }

  function knowsMove(entry, moveId) {
    return !!(entry && Array.isArray(entry.moves) && entry.moves.indexOf(moveId) >= 0);
  }

  function isUtility(code) {
    return !!UTILITY_CODES[code];
  }

  function fold(value) {
    return String(value || "").toLowerCase().replace(/[-_]/g, "");
  }

  function speciesIndex(data) {
    const byId = new Map();
    const byFold = new Map();
    for (const species of data.species || []) {
      byId.set(species.id, species);
      byFold.set(fold(species.key), species);
      byFold.set(fold(species.name), species);
    }
    return { byId, byFold };
  }

  function speciesFromWild(index, mon) {
    return index.byFold.get(fold(mon.symbol)) || index.byFold.get(fold(mon.species)) || null;
  }

  function fieldCodes(species) {
    const codes = [];
    for (const row of (species && species.learnset && species.learnset.machine) || []) {
      if (row.machine && (row.machine.indexOf("HM") === 0 || row.machine === "TM08")) {
        codes.push(row.machine);
      }
    }
    return codes;
  }

  function learns(species, code) {
    return fieldCodes(species).indexOf(code) >= 0;
  }

  function moveMeta(data, code) {
    const machine = data.machines && data.machines[code];
    const move = machine && data.moves ? data.moves[String(machine.move)] : null;
    const field = FIELD_MOVES.find((row) => row.code === code);
    return {
      code,
      short: (move && move.name) || (field && field.short) || code,
      label: field ? field.code + " " + ((move && move.name) || field.short) : code,
    };
  }

  function partyName(entry, species) {
    return (entry && entry.nickname) || (species && species.name) || "Unknown";
  }

  function coverage(opts) {
    const data = opts.data;
    const party = opts.party || [];
    const index = speciesIndex(data);
    return FIELD_MOVES.map((field) => {
      const meta = moveMeta(data, field.code);
      const machine = data.machines && data.machines[field.code];
      const moveId = machine ? machine.move : null;
      const learned = [];
      const covering = [];
      const soft = [];
      for (const entry of party) {
        const species = index.byId.get(entry.speciesId);
        if (!species) continue;
        const person = {
          id: entry.id,
          name: partyName(entry, species),
          role: hmRoleOf(entry),
        };
        if (moveId != null && knowsMove(entry, moveId)) {
          learned.push(person);
          continue;
        }
        if (person.role === "no-hms" || !learns(species, field.code)) continue;
        if (person.role === "helper" || !isUtility(field.code)) covering.push(person);
        else soft.push(person);
      }
      const by = learned.concat(covering).map((row) => row.name);
      const status = learned.length ? "learned" : covering.length ? "can-learn" : "uncovered";
      return {
        code: field.code,
        short: meta.short,
        label: meta.label,
        covered: by.length > 0,
        status,
        by,
        learned,
        covering,
        soft,
        utility: isUtility(field.code),
      };
    });
  }

  function coverageWho(row) {
    if (row.learned && row.learned.length) {
      return row.learned.map((person) => person.name).join(", ") + " (learned)";
    }
    if (row.covering && row.covering.length) {
      return row.covering.map((person) => person.name).join(", ") + " (can learn)";
    }
    if (row.soft && row.soft.length) {
      return "uncovered · " + row.soft.map((person) => person.name).join(", ") + " can learn";
    }
    return "uncovered";
  }

  function canLearnActions(coverRows) {
    const seen = new Map();
    for (const row of coverRows || []) {
      for (const person of (row.covering || []).concat(row.soft || [])) {
        if (!seen.has(person.id)) seen.set(person.id, person);
      }
    }
    return Array.from(seen.values());
  }

  function stepIndexById(steps, id) {
    return steps.findIndex((step) => step.id === id);
  }

  function surfAvailable(steps, stepIndex) {
    const fog = stepIndexById(steps, "fog");
    return fog >= 0 && stepIndex >= fog;
  }

  function surfObtained(steps, stepIndex) {
    const ecruteak = stepIndexById(steps, "ecruteak");
    return ecruteak >= 0 && stepIndex > ecruteak;
  }

  function timeLabel(times) {
    const land = LAND_TIMES.filter((time) => times.indexOf(time) >= 0);
    const surfing = times.indexOf("surfing") >= 0;
    if (land.length === 3) return "any time";
    if (land.length) return land.join("/");
    if (surfing) return "surfing";
    return times.join("/");
  }

  function levelLabel(min, max) {
    return min === max ? "Lv " + min : "Lv " + min + "–" + max;
  }

  function mentionsMove(step, field) {
    const blob = [step.title, step.next, (step.gates || []).join(" "), (step.walkTools || []).join(" ")].join(" ");
    if ((step.walkTools || []).indexOf(field.short) >= 0) return true;
    if (field.short === "Rock Smash") return /rock smash/i.test(blob);
    return new RegExp("\\b" + field.short + "\\b").test(blob);
  }

  function relevantMoves(steps, stepIndex) {
    const step = steps[stepIndex];
    const nextRequired = FIELD_MOVES
      .filter((field) => !field.optional)
      .map((field) => ({ field, need: stepIndexById(steps, field.needId) }))
      .filter((row) => row.need >= stepIndex)
      .sort((a, b) => a.need - b.need)[0];

    return FIELD_MOVES.filter((field) => {
      const need = stepIndexById(steps, field.needId);
      const obtain = stepIndexById(steps, field.obtainId);
      if (mentionsMove(step, field)) return true;
      if (need === stepIndex || obtain === stepIndex) return true;
      if (nextRequired && nextRequired.field.code === field.code) return true;
      if (need >= stepIndex && need - stepIndex <= LOOKAHEAD) return true;
      if (obtain >= stepIndex && obtain - stepIndex <= LOOKAHEAD) return true;
      if (field.windows && field.windows.indexOf(step.id) >= 0) return true;
      return false;
    });
  }

  function encounterAllowed(mon, steps, stepIndex, forCode) {
    if (mon.time !== "surfing") return true;
    if (forCode === "HM03" && !surfObtained(steps, stepIndex)) return false;
    return surfAvailable(steps, stepIndex);
  }

  function collectAreaCatches(step, data, index, steps, stepIndex, forCode) {
    const bySpecies = new Map();
    for (const map of step.maps || []) {
      for (const mon of map.wild || []) {
        if (!encounterAllowed(mon, steps, stepIndex, forCode)) continue;
        const species = speciesFromWild(index, mon);
        if (!species || (forCode && !learns(species, forCode))) continue;
        const key = species.id;
        let row = bySpecies.get(key);
        if (!row) {
          row = {
            speciesId: species.id,
            species: species.name,
            symbol: mon.symbol,
            min: mon.min,
            max: mon.max,
            times: [],
            methods: [],
            stepId: step.id,
            stepTitle: step.title,
            codes: fieldCodes(species),
          };
          bySpecies.set(key, row);
        }
        row.min = Math.min(row.min, mon.min);
        row.max = Math.max(row.max, mon.max);
        if (row.times.indexOf(mon.time) < 0) row.times.push(mon.time);
        const method = mon.time === "surfing" ? "surfing" : "land";
        if (row.methods.indexOf(method) < 0) row.methods.push(method);
      }
    }
    return Array.from(bySpecies.values()).map((row) => {
      const landTimes = row.times.filter((time) => time !== "surfing");
      const displayTimes = landTimes.length ? landTimes : row.times;
      return Object.assign(row, {
        times: displayTimes,
        timeLabel: timeLabel(displayTimes),
        levelLabel: levelLabel(row.min, row.max),
        allDay: LAND_TIMES.every((time) => displayTimes.indexOf(time) >= 0),
        surfingOnly: row.methods.length === 1 && row.methods[0] === "surfing",
        otherMoves: row.codes.map((code) => moveMeta(data, code).short),
      });
    });
  }

  function rankCatches(rows) {
    return rows.slice().sort((a, b) => {
      if (a.surfingOnly !== b.surfingOnly) return a.surfingOnly ? 1 : -1;
      if (b.codes.length !== a.codes.length) return b.codes.length - a.codes.length;
      if (a.allDay !== b.allDay) return a.allDay ? -1 : 1;
      if (b.times.length !== a.times.length) return b.times.length - a.times.length;
      if (a.min !== b.min) return a.min - b.min;
      return a.species.localeCompare(b.species);
    });
  }

  function landCatches(rows) {
    return rows.filter((row) => !row.surfingOnly);
  }

  function nearbyRows(rows) {
    return rankCatches(rows).map((row) => Object.assign(row, { nearby: true }));
  }

  function catchesFor(opts) {
    const { guide, data, stepIndex, code } = opts;
    const steps = guide.steps || [];
    const index = speciesIndex(data);
    const here = collectAreaCatches(steps[stepIndex], data, index, steps, stepIndex, code);
    const hereLand = landCatches(here);
    if (hereLand.length) {
      return rankCatches(hereLand).map((row) => Object.assign(row, { nearby: false }));
    }
    for (let i = stepIndex - 1; i >= 0; i--) {
      const earlierLand = landCatches(collectAreaCatches(steps[i], data, index, steps, stepIndex, code));
      if (earlierLand.length) return nearbyRows(earlierLand);
    }
    if (here.length) {
      return rankCatches(here).map((row) => Object.assign(row, { nearby: false }));
    }
    for (let i = stepIndex - 1; i >= 0; i--) {
      const earlier = collectAreaCatches(steps[i], data, index, steps, stepIndex, code);
      if (earlier.length) return nearbyRows(earlier);
    }
    const lastLook = Math.min(steps.length - 1, stepIndex + LOOKAHEAD);
    for (let i = stepIndex + 1; i <= lastLook; i++) {
      const laterLand = landCatches(collectAreaCatches(steps[i], data, index, steps, stepIndex, code));
      if (laterLand.length) return nearbyRows(laterLand);
    }
    return [];
  }

  function bestCatchStepId(guide, data, stepIndex, code) {
    const steps = guide.steps || [];
    const index = speciesIndex(data);
    let best = null;
    let bestStep = null;
    for (let i = 0; i <= stepIndex; i++) {
      const rows = rankCatches(collectAreaCatches(steps[i], data, index, steps, stepIndex, code));
      if (!rows.length) continue;
      const top = rows[0];
      if (!best
        || top.codes.length > best.codes.length
        || (top.codes.length === best.codes.length && top.allDay && !best.allDay)
        || (top.codes.length === best.codes.length && top.allDay === best.allDay && top.times.length > best.times.length)) {
        best = top;
        bestStep = steps[i].id;
      }
    }
    return bestStep;
  }

  function formatCatch(row) {
    const extras = row.otherMoves && row.otherMoves.length ? " — " + row.otherMoves.join(", ") : "";
    const where = row.nearby ? " · " + row.stepTitle : "";
    return row.species + " (" + row.levelLabel + ", " + row.timeLabel + ")" + extras + where;
  }

  function coveredLine(row) {
    if (row.status === "learned") {
      return row.label + " · " + row.learned.map((person) => person.name).join(", ") + " (learned)";
    }
    const names = (row.covering && row.covering.length ? row.covering : []).map((person) => person.name);
    return row.label + " · " + (names.length ? names.join(", ") : row.by.join(", ")) + " (can learn)";
  }

  function softNote(row) {
    if (!row.soft || !row.soft.length) return "";
    const names = row.soft.map((person) => person.name).join(", ");
    return names + " can learn " + row.label + ", or catch an HM helper:";
  }

  function planStep(opts) {
    const guide = opts.guide;
    const data = opts.data;
    const party = opts.party || [];
    const steps = guide.steps || [];
    const stepIndex = typeof opts.stepIndex === "number"
      ? opts.stepIndex
      : steps.findIndex((step) => step.id === opts.stepId);
    const step = steps[stepIndex];
    const cover = coverage({ data, party });
    const coverByCode = new Map(cover.map((row) => [row.code, row]));
    const relevant = relevantMoves(steps, stepIndex);
    const relevantCodes = new Set(relevant.map((field) => field.code));

    for (const field of FIELD_MOVES) {
      const need = stepIndexById(steps, field.needId);
      if (need < stepIndex) continue;
      const coverRow = coverByCode.get(field.code);
      if (coverRow && coverRow.covered) continue;
      if (bestCatchStepId(guide, data, stepIndex, field.code) === step.id) {
        relevantCodes.add(field.code);
      }
    }

    const callouts = [];
    for (const field of FIELD_MOVES) {
      if (!relevantCodes.has(field.code)) continue;
      const coverRow = coverByCode.get(field.code);
      const meta = moveMeta(data, field.code);
      if (coverRow.covered) {
        callouts.push({
          code: field.code,
          short: meta.short,
          label: meta.label,
          covered: true,
          by: coverRow.by,
          status: coverRow.status,
          learned: coverRow.learned,
          covering: coverRow.covering,
          soft: coverRow.soft,
          line: coveredLine(coverRow),
          catches: [],
        });
        continue;
      }
      const catches = catchesFor({ guide, data, stepIndex, code: field.code }).slice(0, 4);
      callouts.push({
        code: field.code,
        short: meta.short,
        label: meta.label,
        covered: false,
        by: [],
        status: "uncovered",
        learned: coverRow.learned,
        covering: coverRow.covering,
        soft: coverRow.soft,
        note: softNote(coverRow),
        upcoming: stepIndex < stepIndexById(steps, field.needId),
        catches,
        lines: catches.map(formatCatch),
      });
    }

    const uncovered = callouts.filter((row) => !row.covered);
    const covered = callouts.filter((row) => row.covered);
    return {
      stepId: step.id,
      stepIndex,
      title: step.title,
      coverage: cover,
      callouts,
      uncovered,
      covered,
      groups: groupUncovered(uncovered),
      actions: canLearnActions(cover),
      showCatchBox: uncovered.length > 0,
    };
  }

  function groupUncovered(uncovered) {
    const groups = [];
    for (const row of uncovered) {
      const key = ((row.lines || []).join("|") || ("none:" + row.code)) + "|" + (row.note || "");
      const existing = groups.find((group) => group.key === key);
      if (existing) {
        existing.rows.push(row);
        existing.labels.push(row.label);
        existing.upcoming = existing.upcoming && row.upcoming;
        if (row.note && existing.notes.indexOf(row.note) < 0) existing.notes.push(row.note);
        for (const person of row.soft || []) {
          if (!existing.soft.some((item) => item.id === person.id)) existing.soft.push(person);
        }
      } else {
        groups.push({
          key,
          rows: [row],
          labels: [row.label],
          upcoming: !!row.upcoming,
          lines: row.lines || [],
          notes: row.note ? [row.note] : [],
          soft: row.soft || [],
        });
      }
    }
    return groups;
  }

  function planGuide(opts) {
    const steps = (opts.guide && opts.guide.steps) || [];
    return steps.map((step, stepIndex) => planStep(Object.assign({}, opts, { stepIndex })));
  }

  root.CrystalHmPlanner = {
    FIELD_MOVES,
    HM_ROLES,
    UTILITY_CODES,
    hmRoleOf,
    coverage,
    coverageWho,
    canLearnActions,
    planStep,
    planGuide,
    formatCatch,
    timeLabel,
    levelLabel,
    fieldCodes,
    learns,
    isUtility,
    surfAvailable,
    surfObtained,
  };
})(typeof globalThis !== "undefined" ? globalThis : this);
