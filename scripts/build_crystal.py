#!/usr/bin/env python3
"""Build compact Crystal (Gen 2) learnset + move-stat JSON from PokéAPI CSVs.

Every numeric move stat is taken from PokéAPI CSVs and rolled back with
move_changelog.csv so values match Generation II / version group 'crystal'.
Nothing is invented. See docs/SOURCES.md and the output meta.sources field.
"""

from __future__ import annotations

import csv
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
OUT_DIR = ROOT / "data" / "generated"
APP_DATA = ROOT / "app" / "data"

CRYSTAL_VG_ID = 4
GENERATION = 2
POKEAPI_COMMIT = "5787c890a4d0650e4c624bf1d17e5e7286b4500c"
POKEAPI_COMMIT_DATE = "2026-12-03"
# pret/pokecrystal snapshot read by scripts/build_guide.py.
POKECRYSTAL_COMMIT = "96e5274b540c3b7f82be6622c18b6c419ea81f72"

# In Gen 2–3, damage category follows type, not the per-move Gen 4+ split.
# Source: types.csv damage_class_id (2=physical, 3=special). Status is per-move.
DAMAGE_CLASS = {1: "status", 2: "physical", 3: "special"}

# TM/HM obtainability in Crystal, from cited walkthroughs — not from PokeAPI.
# HMs are received once and are reusable; TMs are consumed when used.
# "buyable" means a shop or Game Corner will sell additional copies.
CRYSTAL_MACHINE_AVAILABILITY = {
    "TM02": {
        "availability": "buyable",
        "where": "Goldenrod Department Store 5F (after Ilex Forest gift)",
        "cost": "2000 Poké Dollars",
        "sources": [
            "https://bulbapedia.bulbagarden.net/wiki/List_of_TM_and_HM_locations_in_Generation_II",
            "https://www.smogon.com/ingame/guides/gsc_tm_locations",
        ],
    },
    "TM08": {
        "availability": "buyable",
        "where": "Goldenrod Department Store 5F (after Route 36 gift)",
        "cost": "1000 Poké Dollars",
        "sources": [
            "https://bulbapedia.bulbagarden.net/wiki/List_of_TM_and_HM_locations_in_Generation_II",
            "https://www.smogon.com/ingame/guides/gsc_tm_locations",
        ],
    },
    "TM10": {
        "availability": "buyable",
        "where": "Celadon Department Store (also found at Lake of Rage)",
        "cost": "3000 Poké Dollars",
        "sources": [
            "https://bulbapedia.bulbagarden.net/wiki/List_of_TM_and_HM_locations_in_Generation_II",
            "https://www.smogon.com/ingame/guides/gsc_tm_locations",
        ],
    },
    "TM11": {
        "availability": "buyable",
        "where": "Celadon Department Store",
        "cost": "2000 Poké Dollars",
        "sources": [
            "https://bulbapedia.bulbagarden.net/wiki/List_of_TM_and_HM_locations_in_Generation_II",
            "https://www.smogon.com/ingame/guides/gsc_tm_locations",
        ],
    },
    "TM14": {
        "availability": "buyable",
        "where": "Goldenrod Game Corner",
        "cost": "5500 coins",
        "sources": [
            "https://bulbapedia.bulbagarden.net/wiki/List_of_TM_and_HM_locations_in_Generation_II",
            "https://www.serebii.net/crystal/tmhm.shtml",
        ],
    },
    "TM15": {
        "availability": "buyable",
        "where": "Celadon Game Corner",
        "cost": "7500 coins",
        "sources": [
            "https://bulbapedia.bulbagarden.net/wiki/List_of_TM_and_HM_locations_in_Generation_II",
            "https://www.serebii.net/crystal/tmhm.shtml",
        ],
    },
    "TM17": {
        "availability": "buyable",
        "where": "Celadon Department Store",
        "cost": "3000 Poké Dollars",
        "sources": [
            "https://bulbapedia.bulbagarden.net/wiki/List_of_TM_and_HM_locations_in_Generation_II",
            "https://www.smogon.com/ingame/guides/gsc_tm_locations",
        ],
    },
    "TM18": {
        "availability": "buyable",
        "where": "Celadon Department Store (also Slowpoke Well)",
        "cost": "2000 Poké Dollars",
        "sources": [
            "https://bulbapedia.bulbagarden.net/wiki/List_of_TM_and_HM_locations_in_Generation_II",
            "https://www.smogon.com/ingame/guides/gsc_tm_locations",
        ],
    },
    "TM25": {
        "availability": "buyable",
        "where": "Goldenrod Game Corner",
        "cost": "5500 coins",
        "sources": [
            "https://bulbapedia.bulbagarden.net/wiki/List_of_TM_and_HM_locations_in_Generation_II",
            "https://www.serebii.net/crystal/tmhm.shtml",
        ],
    },
    "TM29": {
        "availability": "buyable",
        "where": "Celadon Game Corner (also one copy at Mr. Psychic's house, Saffron)",
        "cost": "3500 coins",
        "sources": [
            "https://bulbapedia.bulbagarden.net/wiki/List_of_TM_and_HM_locations_in_Generation_II",
            "https://www.serebii.net/crystal/tmhm.shtml",
        ],
    },
    "TM32": {
        "availability": "buyable",
        "where": "Celadon Game Corner",
        "cost": "1500 coins",
        "sources": [
            "https://bulbapedia.bulbagarden.net/wiki/List_of_TM_and_HM_locations_in_Generation_II",
            "https://www.serebii.net/crystal/tmhm.shtml",
        ],
    },
    "TM33": {
        "availability": "buyable",
        "where": "Goldenrod Department Store 5F",
        "cost": "3000 Poké Dollars",
        "sources": [
            "https://bulbapedia.bulbagarden.net/wiki/List_of_TM_and_HM_locations_in_Generation_II",
            "https://www.serebii.net/crystal/tmhm.shtml",
        ],
    },
    "TM37": {
        "availability": "buyable",
        "where": "Celadon Department Store",
        "cost": "2000 Poké Dollars",
        "sources": [
            "https://bulbapedia.bulbagarden.net/wiki/List_of_TM_and_HM_locations_in_Generation_II",
            "https://www.smogon.com/ingame/guides/gsc_tm_locations",
        ],
    },
    "TM38": {
        "availability": "buyable",
        "where": "Goldenrod Game Corner",
        "cost": "5500 coins",
        "sources": [
            "https://bulbapedia.bulbagarden.net/wiki/List_of_TM_and_HM_locations_in_Generation_II",
            "https://www.serebii.net/crystal/tmhm.shtml",
        ],
    },
    "TM41": {
        "availability": "buyable",
        "where": "Goldenrod Department Store 5F",
        "cost": "3000 Poké Dollars",
        "sources": [
            "https://bulbapedia.bulbagarden.net/wiki/List_of_TM_and_HM_locations_in_Generation_II",
            "https://www.serebii.net/crystal/tmhm.shtml",
        ],
    },
    "TM48": {
        "availability": "buyable",
        "where": "Goldenrod Department Store 5F",
        "cost": "3000 Poké Dollars",
        "sources": [
            "https://bulbapedia.bulbagarden.net/wiki/List_of_TM_and_HM_locations_in_Generation_II",
            "https://www.serebii.net/crystal/tmhm.shtml",
        ],
    },
    "HM01": {"availability": "reusable-hm", "where": "Ilex Forest", "cost": None, "sources": ["https://bulbapedia.bulbagarden.net/wiki/List_of_TM_and_HM_locations_in_Generation_II", "https://www.serebii.net/crystal/tmhm.shtml"]},
    "HM02": {"availability": "reusable-hm", "where": "Cianwood City", "cost": None, "sources": ["https://bulbapedia.bulbagarden.net/wiki/List_of_TM_and_HM_locations_in_Generation_II", "https://www.serebii.net/crystal/tmhm.shtml"]},
    "HM03": {"availability": "reusable-hm", "where": "Ecruteak City (Kimono Girls)", "cost": None, "sources": ["https://bulbapedia.bulbagarden.net/wiki/List_of_TM_and_HM_locations_in_Generation_II", "https://www.serebii.net/crystal/tmhm.shtml"]},
    "HM04": {"availability": "reusable-hm", "where": "Olivine City", "cost": None, "sources": ["https://bulbapedia.bulbagarden.net/wiki/List_of_TM_and_HM_locations_in_Generation_II", "https://www.serebii.net/crystal/tmhm.shtml"]},
    "HM05": {"availability": "reusable-hm", "where": "Sprout Tower", "cost": None, "sources": ["https://bulbapedia.bulbagarden.net/wiki/List_of_TM_and_HM_locations_in_Generation_II", "https://www.serebii.net/crystal/tmhm.shtml"]},
    "HM06": {"availability": "reusable-hm", "where": "Team Rocket HQ, Mahogany", "cost": None, "sources": ["https://bulbapedia.bulbagarden.net/wiki/List_of_TM_and_HM_locations_in_Generation_II", "https://www.serebii.net/crystal/tmhm.shtml"]},
    "HM07": {"availability": "reusable-hm", "where": "Ice Path", "cost": None, "sources": ["https://bulbapedia.bulbagarden.net/wiki/List_of_TM_and_HM_locations_in_Generation_II", "https://www.serebii.net/crystal/tmhm.shtml"]},
}

TUTOR_INFO = {
    "location": "Outside the Goldenrod Game Corner",
    "npc": "Bill's father",
    "days": ["Wednesday", "Saturday"],
    "cost": 4000,
    "costUnit": "coins",
    "prerequisites": [
        "Entered the Hall of Fame (Champion defeated)",
        "Coin Case",
    ],
    "limit": "Teaches one move per visit, then leaves until the next Wednesday or Saturday.",
    "moveIds": [53, 85, 58],  # Flamethrower, Thunderbolt, Ice Beam
    "sources": [
        "https://bulbapedia.bulbagarden.net/wiki/Move_Tutor",
        "https://www.serebii.net/crystal/movetutor.shtml",
    ],
}

# Expected Crystal learnsets for verification (Bulbapedia Gen II pages, cross-checked with Serebii).
# Level-up names and levels; machines as TM/HM codes; tutors as names.
EXPECTED = {
    "typhlosion": {
        "sources": [
            "https://bulbapedia.bulbagarden.net/wiki/Typhlosion_(Pok%C3%A9mon)/Generation_II_learnset",
            "https://serebii.net/pokedex-gs/157.shtml",
        ],
        "levelUp": [
            (1, "Tackle"),
            (1, "Leer"),
            (1, "Smokescreen"),
            (1, "Ember"),
            (6, "Smokescreen"),
            (12, "Ember"),
            (21, "Quick Attack"),
            (31, "Flame Wheel"),
            (45, "Swift"),
            (60, "Flamethrower"),
        ],
        "machines": [
            "TM01", "TM02", "TM03", "TM04", "TM05", "TM06", "TM08", "TM10",
            "TM11", "TM13", "TM15", "TM17", "TM20", "TM21", "TM23", "TM26",
            "TM27", "TM28", "TM31", "TM32", "TM34", "TM35", "TM38", "TM39",
            "TM40", "TM41", "TM43", "TM44", "TM45", "TM48", "TM49",
            "HM01", "HM04",
        ],
        "tutors": ["Flamethrower"],
        "stats": {
            "Tackle": {"power": 35, "accuracy": 95, "pp": 35, "type": "normal"},
            "Flamethrower": {"power": 95, "accuracy": 100, "pp": 15, "type": "fire"},
            "Fire Blast": {"power": 120, "accuracy": 85, "pp": 5, "type": "fire"},
            "Dig": {"power": 60, "accuracy": 100, "pp": 10, "type": "ground"},
            "Toxic": {"power": None, "accuracy": 85, "pp": 10, "type": "poison"},
            "Swift": {"power": 60, "accuracy": None, "pp": 20, "type": "normal"},
            "Cut": {"power": 50, "accuracy": 95, "pp": 30, "type": "normal"},
        },
    },
    "gengar": {
        "sources": [
            "https://bulbapedia.bulbagarden.net/wiki/Gengar_(Pok%C3%A9mon)/Generation_II_learnset",
        ],
        "levelUp": [
            (1, "Hypnosis"),
            (1, "Lick"),
            (1, "Spite"),
            (8, "Spite"),
            (13, "Mean Look"),
            (16, "Curse"),
            (21, "Night Shade"),
            (31, "Confuse Ray"),
            (39, "Dream Eater"),
            (48, "Destiny Bond"),
        ],
        "machines": [
            "TM01", "TM02", "TM03", "TM06", "TM07", "TM08", "TM09", "TM10",
            "TM11", "TM13", "TM15", "TM17", "TM18", "TM19", "TM20", "TM21",
            "TM25", "TM27", "TM29", "TM30", "TM32", "TM33", "TM34", "TM35",
            "TM41", "TM42", "TM44", "TM45", "TM46", "TM48", "TM50",
            "HM04",
        ],
        "tutors": ["Thunderbolt"],
        "stats": {
            "Hypnosis": {"power": None, "accuracy": 60, "pp": 20, "type": "psychic"},
            "Thunderbolt": {"power": 95, "accuracy": 100, "pp": 15, "type": "electric"},
            "Thunder": {"power": 120, "accuracy": 70, "pp": 10, "type": "electric"},
            "Shadow Ball": {"power": 80, "accuracy": 100, "pp": 15, "type": "ghost"},
            "Giga Drain": {"power": 60, "accuracy": 100, "pp": 5, "type": "grass"},
            "Curse": {"power": None, "accuracy": None, "pp": 10, "type": "unknown"},
        },
    },
}


def read_csv(name: str) -> list[dict[str, str]]:
    path = RAW / name
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def parse_int(value: str | None) -> int | None:
    if value is None or value == "":
        return None
    return int(value)


def clean_text(text: str | None) -> str | None:
    if not text:
        return None
    text = text.replace("\u00ad", "")  # soft hyphen in PokéAPI flavor text
    text = text.replace("\r", " ")
    text = text.replace("\n", " ")
    text = re.sub(r"\s+", " ", text).strip()
    return text or None


def fill_effect(text: str | None, chance: int | None) -> str | None:
    text = clean_text(text)
    if not text:
        return None
    if chance is not None:
        text = text.replace("$effect_chance", str(chance))
    return text


def load_tables():
    vg_rows = read_csv("version_groups.csv")
    version_groups = {int(r["id"]): r for r in vg_rows}
    vg_order = {int(r["id"]): int(r["order"]) for r in vg_rows}

    type_names = {}
    for r in read_csv("type_names.csv"):
        if r["local_language_id"] == "9":
            type_names[int(r["type_id"])] = r["name"]

    types = {}
    for r in read_csv("types.csv"):
        tid = int(r["id"])
        types[tid] = {
            "id": tid,
            "key": r["identifier"],
            "name": type_names.get(tid, r["identifier"]),
            "generation": int(r["generation_id"]),
            "category": DAMAGE_CLASS.get(parse_int(r["damage_class_id"]) or 0),
        }

    move_names = {}
    for r in read_csv("move_names.csv"):
        if r["local_language_id"] == "9":
            move_names[int(r["move_id"])] = r["name"]

    flavor = {}
    for r in read_csv("move_flavor_text.csv"):
        if r["language_id"] == "9" and int(r["version_group_id"]) == CRYSTAL_VG_ID:
            flavor[int(r["move_id"])] = clean_text(r["flavor_text"])

    effect_prose = {}
    for r in read_csv("move_effect_prose.csv"):
        if r["local_language_id"] == "9":
            effect_prose[int(r["move_effect_id"])] = {
                "short": r["short_effect"],
                "long": r["effect"],
            }

    # Old effect text that applied before a later change.
    effect_changelog = defaultdict(list)
    for r in read_csv("move_effect_changelog.csv"):
        effect_changelog[int(r["effect_id"])].append(
            {
                "id": int(r["id"]),
                "vg": int(r["changed_in_version_group_id"]),
                "order": vg_order[int(r["changed_in_version_group_id"])],
            }
        )
    changelog_prose = {}
    prose_path = RAW / "move_effect_changelog_prose.csv"
    if prose_path.exists():
        for r in read_csv("move_effect_changelog_prose.csv"):
            if r["local_language_id"] == "9":
                changelog_prose[int(r["move_effect_changelog_id"])] = r["effect"]

    changelog = defaultdict(list)
    for r in read_csv("move_changelog.csv"):
        vg = int(r["changed_in_version_group_id"])
        changelog[int(r["move_id"])].append(
            {
                "order": vg_order[vg],
                "vg": vg,
                "type_id": parse_int(r["type_id"]),
                "power": parse_int(r["power"]),
                "pp": parse_int(r["pp"]),
                "accuracy": parse_int(r["accuracy"]),
                "priority": parse_int(r["priority"]),
                "effect_id": parse_int(r["effect_id"]),
                "effect_chance": parse_int(r["effect_chance"]),
            }
        )

    moves_current = {int(r["id"]): r for r in read_csv("moves.csv")}

    machines_by_move = {}
    item_ident = {int(r["id"]): r["identifier"] for r in read_csv("items.csv")}
    for r in read_csv("machines.csv"):
        if int(r["version_group_id"]) != CRYSTAL_VG_ID:
            continue
        move_id = int(r["move_id"])
        ident = item_ident[int(r["item_id"])]  # tm01 / hm01
        kind = ident[:2].upper()
        num = int(ident[2:])
        machines_by_move[move_id] = {
            "code": f"{kind}{num:02d}",
            "kind": kind,
            "number": num,
        }

    species_names = {}
    for r in read_csv("pokemon_species_names.csv"):
        if r["local_language_id"] == "9":
            species_names[int(r["pokemon_species_id"])] = r["name"]

    pokemon_rows = [
        r
        for r in read_csv("pokemon.csv")
        if r["is_default"] == "1" and int(r["species_id"]) <= 251
    ]

    current_types = defaultdict(dict)
    for r in read_csv("pokemon_types.csv"):
        current_types[int(r["pokemon_id"])][int(r["slot"])] = int(r["type_id"])

    past_types = defaultdict(list)
    for r in read_csv("pokemon_types_past.csv"):
        past_types[int(r["pokemon_id"])].append(r)

    stats = defaultdict(dict)
    for r in read_csv("pokemon_stats.csv"):
        pid = int(r["pokemon_id"])
        sid = int(r["stat_id"])
        stats[pid][sid] = int(r["base_stat"])

    learnsets = defaultdict(lambda: {"levelUp": [], "machine": [], "tutor": [], "egg": []})
    used_move_ids = set()
    for r in read_csv("pokemon_moves.csv"):
        if int(r["version_group_id"]) != CRYSTAL_VG_ID:
            continue
        pid = int(r["pokemon_id"])
        mid = int(r["move_id"])
        method = int(r["pokemon_move_method_id"])
        used_move_ids.add(mid)
        if method == 1:
            learnsets[pid]["levelUp"].append(
                {
                    "move": mid,
                    "level": int(r["level"]),
                    "order": parse_int(r["order"]),
                }
            )
        elif method == 2:
            learnsets[pid]["egg"].append({"move": mid})
        elif method == 3:
            learnsets[pid]["tutor"].append({"move": mid})
        elif method == 4:
            machine = machines_by_move.get(mid)
            entry = {"move": mid}
            if machine:
                entry["machine"] = machine["code"]
                entry["kind"] = machine["kind"]
            learnsets[pid]["machine"].append(entry)

    # Type efficacy at Gen 2: current chart, overlaid with past rows whose
    # generation_id >= 2 (values that still applied through Gen II or later).
    efficacy = {}
    for r in read_csv("type_efficacy.csv"):
        efficacy[(int(r["damage_type_id"]), int(r["target_type_id"]))] = int(r["damage_factor"])
    for r in read_csv("type_efficacy_past.csv"):
        if int(r["generation_id"]) >= GENERATION:
            efficacy[(int(r["damage_type_id"]), int(r["target_type_id"]))] = int(r["damage_factor"])

    return {
        "version_groups": version_groups,
        "vg_order": vg_order,
        "types": types,
        "move_names": move_names,
        "flavor": flavor,
        "effect_prose": effect_prose,
        "effect_changelog": effect_changelog,
        "changelog_prose": changelog_prose,
        "changelog": changelog,
        "moves_current": moves_current,
        "machines_by_move": machines_by_move,
        "species_names": species_names,
        "pokemon_rows": pokemon_rows,
        "current_types": current_types,
        "past_types": past_types,
        "stats": stats,
        "learnsets": learnsets,
        "used_move_ids": used_move_ids,
        "efficacy": efficacy,
        "crystal_order": vg_order[CRYSTAL_VG_ID],
    }


def historical_effect_text(tables, effect_id: int, chance: int | None) -> tuple[str | None, str | None]:
    """Return (short_effect, long_effect) as of Crystal when changelog prose exists."""
    prose = tables["effect_prose"].get(effect_id)
    short = fill_effect(prose["short"] if prose else None, chance)
    long = fill_effect(prose["long"] if prose else None, chance)
    # If this effect_id's description changed after Crystal, use the old prose
    # (the text that applied before that later change). Changelog prose is the
    # full effect, not the short one.
    later = [
        e
        for e in tables["effect_changelog"].get(effect_id, [])
        if e["order"] > tables["crystal_order"]
    ]
    if later:
        later.sort(key=lambda e: e["order"])  # earliest change after Crystal
        old = tables["changelog_prose"].get(later[0]["id"])
        if old:
            long = fill_effect(old, chance)
    return short, long


def reconstruct_move(tables, move_id: int) -> dict:
    row = tables["moves_current"][move_id]
    stats = {
        "type_id": int(row["type_id"]),
        "power": parse_int(row["power"]),
        "pp": parse_int(row["pp"]),
        "accuracy": parse_int(row["accuracy"]),
        "priority": parse_int(row["priority"]) or 0,
        "effect_id": parse_int(row["effect_id"]),
        "effect_chance": parse_int(row["effect_chance"]),
        "damage_class_id": parse_int(row["damage_class_id"]),
    }
    # Roll back changes that happened after Crystal, newest first.
    changes = sorted(tables["changelog"].get(move_id, []), key=lambda c: c["order"], reverse=True)
    applied = []
    for change in changes:
        if change["order"] <= tables["crystal_order"]:
            continue
        for field in ("type_id", "power", "pp", "accuracy", "priority", "effect_id", "effect_chance"):
            if change[field] is not None:
                stats[field] = change[field]
        applied.append(change["vg"])

    type_id = stats["type_id"]
    type_info = tables["types"][type_id]
    modern_class = DAMAGE_CLASS.get(stats["damage_class_id"] or 0, "status")
    if modern_class == "status":
        category = "status"
    else:
        category = type_info["category"] or modern_class

    # Hidden Power and similar: changelog may roll power back to a placeholder 1
    # meaning "variable". Do not publish 1 as if it were the battle power.
    power = stats["power"]
    variable_power = False
    if move_id == 237:  # hidden-power: Gen II power depends on DVs (not a fixed 60)
        power = None
        variable_power = True

    short, long = historical_effect_text(tables, stats["effect_id"] or 0, stats["effect_chance"])
    flavor = tables["flavor"].get(move_id)

    return {
        "id": move_id,
        "key": row["identifier"],
        "name": tables["move_names"].get(move_id, row["identifier"]),
        "type": type_info["key"],
        "typeName": "???" if type_info["key"] == "unknown" else type_info["name"],
        "power": power,
        "accuracy": stats["accuracy"],
        "pp": stats["pp"],
        "category": category,
        "priority": stats["priority"],
        "effectChance": stats["effect_chance"],
        "variablePower": variable_power or None,
        "shortEffect": short,
        "effect": long,
        "flavor": flavor,  # in-game Crystal English flavor text
        "_changelogVgs": applied or None,
    }


def species_types(tables, pokemon_id: int) -> list[str]:
    # pokemon_types_past.generation_id is the last generation in which that
    # typing applied. Keep a past row when it still covers Gen II (generation
    # >= 2). Clefairy's Normal typing is generation 5, so it stays Normal in
    # Crystal instead of the modern Fairy type. Magnemite and Magneton are
    # Electric-only only in generation 1; Steel was added in Gen II, and their
    # current Electric/Steel typing is the Crystal typing. Do not override it.
    past = tables["past_types"].get(pokemon_id, [])
    applicable = [p for p in past if int(p["generation_id"]) >= GENERATION]
    if applicable:
        # If multiple generations, pick the earliest past record that still
        # covers Gen II (the smallest generation_id >= 2). For Fairy changes
        # there is only generation_id=5, which covers Gen II–V.
        gen = min(int(p["generation_id"]) for p in applicable)
        slots = {
            int(p["slot"]): tables["types"][int(p["type_id"])]["key"]
            for p in applicable
            if int(p["generation_id"]) == gen
        }
        return [slots[s] for s in sorted(slots)]
    slots = tables["current_types"].get(pokemon_id, {})
    return [tables["types"][slots[s]]["key"] for s in sorted(slots)]


def build_type_chart(tables) -> dict:
    chart = {}
    for (atk, df), factor in tables["efficacy"].items():
        atk_t = tables["types"].get(atk)
        df_t = tables["types"].get(df)
        if not atk_t or not df_t:
            continue
        if atk_t["generation"] > GENERATION or df_t["generation"] > GENERATION:
            continue
        if atk_t["key"] in ("shadow",) or df_t["key"] in ("shadow",):
            continue
        chart.setdefault(atk_t["key"], {})[df_t["key"]] = factor
    return chart


def build_payload(tables) -> dict:
    crystal_moves = {}
    for mid in sorted(tables["used_move_ids"]):
        rec = reconstruct_move(tables, mid)
        rec.pop("_changelogVgs", None)
        # Drop null-only flag
        if not rec.get("variablePower"):
            rec.pop("variablePower", None)
        crystal_moves[str(mid)] = rec

    machines_out = {}
    for mid, machine in tables["machines_by_move"].items():
        code = machine["code"]
        avail = CRYSTAL_MACHINE_AVAILABILITY.get(code)
        entry = {
            "code": code,
            "kind": machine["kind"],
            "number": machine["number"],
            "move": mid,
        }
        if avail:
            entry["availability"] = avail["availability"]
            entry["where"] = avail["where"]
            entry["cost"] = avail["cost"]
        else:
            # Not listed as a shop TM in the cited sources: treat as a single
            # found/gift copy. HMs are all listed above.
            entry["availability"] = "one-time"
            entry["where"] = None
            entry["cost"] = None
        machines_out[code] = entry

    species = []
    for row in sorted(tables["pokemon_rows"], key=lambda r: int(r["species_id"])):
        pid = int(row["id"])
        sid = int(row["species_id"])
        ls = tables["learnsets"].get(pid)
        if not ls:
            continue
        level_up = sorted(
            ls["levelUp"],
            key=lambda e: (e["level"], e["order"] if e["order"] is not None else 99, e["move"]),
        )
        # Strip empty order from output
        level_up_out = [{"move": e["move"], "level": e["level"]} for e in level_up]
        st = tables["stats"].get(pid, {})
        entry = {
            "id": sid,
            "key": row["identifier"],
            "name": tables["species_names"].get(sid, row["identifier"]),
            "types": species_types(tables, pid),
            "baseStats": {
                "hp": st.get(1),
                "atk": st.get(2),
                "def": st.get(3),
                "spa": st.get(4),
                "spd": st.get(5),
                "spe": st.get(6),
            },
            "learnset": {
                "levelUp": level_up_out,
                "machine": sorted(ls["machine"], key=lambda e: e.get("machine") or ""),
                "tutor": ls["tutor"],
                "egg": ls["egg"],
            },
        }
        species.append(entry)

    types_out = []
    for t in tables["types"].values():
        if t["generation"] <= GENERATION and t["key"] not in ("shadow",):
            types_out.append(
                {
                    "id": t["id"],
                    "key": t["key"],
                    "name": "???" if t["key"] == "unknown" else t["name"],
                    "category": t["category"],
                }
            )
    types_out.sort(key=lambda t: t["id"])

    return {
        "versionGroup": "crystal",
        "generation": 2,
        "gameName": "Pokémon Crystal",
        "meta": {
            "builtFor": "offline Crystal moveset companion",
            "sources": {
                "learnsetsAndStats": {
                    "name": "PokéAPI CSV (data/v2/csv)",
                    "url": "https://github.com/PokeAPI/pokeapi/tree/master/data/v2/csv",
                    "license": "BSD-3-Clause",
                    "licenseUrl": "https://github.com/PokeAPI/pokeapi/blob/master/LICENSE.md",
                    "commit": POKEAPI_COMMIT,
                    "commitDate": POKEAPI_COMMIT_DATE,
                    "files": [
                        "pokemon_moves.csv (version_group_id=4 crystal)",
                        "moves.csv + move_changelog.csv (Gen II stats)",
                        "machines.csv, move_names.csv, move_flavor_text.csv (vg 4, en)",
                        "move_effect_prose.csv + move_effect_changelog.csv",
                        "pokemon_types.csv + pokemon_types_past.csv",
                        "type_efficacy.csv + type_efficacy_past.csv",
                    ],
                },
                "tutorAndTmLocations": {
                    "name": "Bulbapedia / Serebii / Smogon GSC TM guide (citations only; not bundled as copied prose)",
                    "urls": TUTOR_INFO["sources"]
                    + [
                        "https://bulbapedia.bulbagarden.net/wiki/List_of_TM_and_HM_locations_in_Generation_II",
                        "https://www.serebii.net/crystal/tmhm.shtml",
                        "https://www.smogon.com/ingame/guides/gsc_tm_locations",
                    ],
                },
            },
            "notes": [
                "In Gen II–III, physical/special category is determined by type, not by the move (except status moves).",
                "move_changelog values are the pre-change stats; they are applied for every change after version group crystal.",
                "Flavor text is the English Crystal in-game entry (move_flavor_text, version_group 4).",
                "shortEffect is the PokéAPI mechanical short description for the historical effect_id; it may be clearer than the in-game flavor line.",
                "Egg moves are included in the data but are not treated as mid-playthrough teacheable moves.",
                "Hidden Power's power is omitted (variable in Gen II; current games use a fixed 60).",
            ],
        },
        "tutor": TUTOR_INFO,
        "types": types_out,
        "typeChart": build_type_chart(tables),
        "machines": machines_out,
        "moves": crystal_moves,
        "species": species,
    }


def verify(payload: dict) -> dict:
    by_key = {s["key"]: s for s in payload["species"]}
    moves = payload["moves"]
    report = {"species": {}, "ok": True}

    def move_name(mid: int) -> str:
        return moves[str(mid)]["name"]

    for key, expected in EXPECTED.items():
        species = by_key.get(key)
        entry = {"sources": expected["sources"], "mismatches": []}
        if not species:
            entry["mismatches"].append("species missing from output")
            report["species"][key] = entry
            report["ok"] = False
            continue

        got_lu = [(e["level"], move_name(e["move"])) for e in species["learnset"]["levelUp"]]
        exp_lu = list(expected["levelUp"])
        # PokéAPI / Bulbapedia may differ on spelling (SmokeScreen vs Smokescreen)
        def norm(name: str) -> str:
            return re.sub(r"[^a-z0-9]", "", name.lower())

        got_lu_n = [(lv, norm(n)) for lv, n in got_lu]
        exp_lu_n = [(lv, norm(n)) for lv, n in exp_lu]
        if got_lu_n != exp_lu_n:
            entry["mismatches"].append(
                {"kind": "level-up", "expected": exp_lu, "got": got_lu}
            )

        got_tm = [e["machine"] for e in species["learnset"]["machine"] if e.get("machine")]
        if sorted(got_tm) != sorted(expected["machines"]):
            entry["mismatches"].append(
                {
                    "kind": "machine",
                    "onlyInExpected": sorted(set(expected["machines"]) - set(got_tm)),
                    "onlyInOutput": sorted(set(got_tm) - set(expected["machines"])),
                }
            )

        got_tutor = [move_name(e["move"]) for e in species["learnset"]["tutor"]]
        if sorted(norm(n) for n in got_tutor) != sorted(norm(n) for n in expected["tutors"]):
            entry["mismatches"].append(
                {"kind": "tutor", "expected": expected["tutors"], "got": got_tutor}
            )

        for name, stat_exp in expected["stats"].items():
            match = None
            for m in moves.values():
                if norm(m["name"]) == norm(name):
                    match = m
                    break
            if not match:
                entry["mismatches"].append({"kind": "stat", "move": name, "error": "missing"})
                continue
            for field in ("power", "accuracy", "pp", "type"):
                got_v = match[field]
                exp_v = stat_exp[field]
                if got_v != exp_v:
                    entry["mismatches"].append(
                        {
                            "kind": "stat",
                            "move": name,
                            "field": field,
                            "expected": exp_v,
                            "got": got_v,
                        }
                    )

        entry["levelUpCount"] = len(got_lu)
        entry["machineCount"] = len(got_tm)
        entry["tutor"] = got_tutor
        entry["types"] = species["types"]
        report["species"][key] = entry
        if entry["mismatches"]:
            report["ok"] = False

    # Tutor moves globally should be exactly the three Crystal tutors.
    tutor_moves = set()
    for s in payload["species"]:
        for e in s["learnset"]["tutor"]:
            tutor_moves.add(move_name(e["move"]))
    report["crystalTutorMoves"] = sorted(tutor_moves)
    if set(tutor_moves) != {"Flamethrower", "Thunderbolt", "Ice Beam"}:
        report["ok"] = False
        report["tutorMismatch"] = sorted(tutor_moves)

    # Crystal typings. Magnemite and Magneton are Electric/Steel (the old
    # Electric-only override was wrong: Steel was added in Gen II, and
    # pokemon_types_past only records Electric for generation 1). Fairy was
    # added in Gen VI, so those past rows must still roll back. Gen II Steel
    # types must keep Steel.
    expected_types = {
        "magnemite": ["electric", "steel"],
        "magneton": ["electric", "steel"],
        "clefairy": ["normal"],
        "clefable": ["normal"],
        "jigglypuff": ["normal"],
        "wigglytuff": ["normal"],
        "mr-mime": ["psychic"],
        "cleffa": ["normal"],
        "igglybuff": ["normal"],
        "togepi": ["normal"],
        "togetic": ["normal", "flying"],
        "marill": ["water"],
        "azumarill": ["water"],
        "snubbull": ["normal"],
        "granbull": ["normal"],
        "forretress": ["bug", "steel"],
        "steelix": ["steel", "ground"],
        "scizor": ["bug", "steel"],
        "skarmory": ["steel", "flying"],
    }
    report["types"] = {}
    for key, expected in expected_types.items():
        species = by_key.get(key)
        got = species["types"] if species else None
        report["types"][key] = got
        if got != expected:
            report["ok"] = False
            report.setdefault("otherMismatches", []).append(
                {"kind": "types", "species": key, "expected": expected, "got": got}
            )

    return report


def main() -> int:
    if not (RAW / "pokemon_moves.csv").exists():
        print(
            "Missing CSVs in data/raw/. They are not committed (see .gitignore).\n"
            "Download the pinned PokéAPI snapshot and rebuild — steps are in the README "
            'under "Rebuild the data".',
            file=sys.stderr,
        )
        return 1
    tables = load_tables()
    payload = build_payload(tables)
    report = verify(payload)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    APP_DATA.mkdir(parents=True, exist_ok=True)
    compact_path = OUT_DIR / "crystal.json"
    pretty_path = OUT_DIR / "crystal.pretty.json"
    report_path = OUT_DIR / "verification.json"
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    pretty = json.dumps(payload, ensure_ascii=False, indent=2)
    compact_path.write_text(text, encoding="utf-8")
    pretty_path.write_text(pretty, encoding="utf-8")
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    app_copy = APP_DATA / "crystal.json"
    app_copy.write_text(text, encoding="utf-8")

    sizes = {
        "crystal.json": compact_path.stat().st_size,
        "crystal.pretty.json": pretty_path.stat().st_size,
        "app/data/crystal.json": app_copy.stat().st_size,
        "species": len(payload["species"]),
        "moves": len(payload["moves"]),
        "machines": len(payload["machines"]),
    }
    print(json.dumps({"sizes": sizes, "verification": report}, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 2


if __name__ == "__main__":
    sys.exit(main())
