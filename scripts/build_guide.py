#!/usr/bin/env python3
"""Build app/data/guide.json from pret/pokecrystal.

The commit is POKECRYSTAL_COMMIT in scripts/build_crystal.py. Step order and
the 'next' sentences live in scripts/guide_steps.json. Items, trainers, marts,
and wild Pokémon are parsed from the disassembly and are not hand-entered.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STEPS_PATH = ROOT / "scripts" / "guide_steps.json"
OUT = ROOT / "app" / "data" / "guide.json"
CRYSTAL = ROOT / "app" / "data" / "crystal.json"


def pinned_commit() -> str:
    text = (ROOT / "scripts" / "build_crystal.py").read_text(encoding="utf-8")
    match = re.search(r'POKECRYSTAL_COMMIT = "([0-9a-f]+)"', text)
    if not match:
        raise SystemExit("POKECRYSTAL_COMMIT is missing from scripts/build_crystal.py")
    return match.group(1)


def strip_comment(line: str) -> str:
    return line.split(";", 1)[0].strip()


def parse_consts(path: Path) -> dict[str, int]:
    value = None
    out: dict[str, int] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = strip_comment(raw)
        if line.startswith("const_def"):
            parts = line.split()
            value = int(parts[1]) if len(parts) > 1 else 0
            continue
        if line.startswith("const ") and value is not None:
            out[line.split()[1]] = value
            value += 1
    return out


def parse_map_sizes(path: Path) -> dict[str, tuple[int, int]]:
    sizes: dict[str, tuple[int, int]] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = strip_comment(raw)
        match = re.match(r"map_const\s+(\w+)\s*,\s*(\d+)\s*,\s*(\d+)", line)
        if match:
            sizes[match.group(1)] = (int(match.group(2)), int(match.group(3)))
    return sizes


def parse_trainer_ids(path: Path) -> dict[str, list[str]]:
    current = None
    groups: dict[str, list[str]] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = strip_comment(raw)
        match = re.match(r"trainerclass\s+(\w+)", line)
        if match:
            current = match.group(1)
            groups.setdefault(current, [])
            continue
        if current and line.startswith("const "):
            groups[current].append(line.split()[1])
    return groups


def pretty_item(symbol: str) -> str:
    text = symbol
    prefix = ""
    if text.startswith("TM_"):
        prefix = "TM "
        text = text[3:]
    elif text.startswith("HM_"):
        prefix = "HM "
        text = text[3:]
    if text.endswith("BERRY") and text != "BERRY":
        text = text[:-5] + "_BERRY"
    if text.endswith("APRICORN"):
        text = text[:-8] + "_APRICORN"
    text = text.replace("__", " ").replace("_", " ")
    words = []
    for word in text.split():
        words.append(word.capitalize())
    return (prefix + " ".join(words)).strip()


def pretty_species(symbol: str, names: dict[str, str]) -> str:
    folded = symbol.lower().replace("_", "")
    if folded in names:
        return names[folded]
    return pretty_item(symbol)


def load_species_names() -> dict[str, str]:
    data = json.loads(CRYSTAL.read_text(encoding="utf-8"))
    out = {}
    for species in data["species"]:
        out[species["key"].replace("-", "")] = species["name"]
    return out


def parse_parties(text: str, trainer_ids: dict[str, list[str]], classes: list[str]) -> dict[tuple[str, str], dict]:
    parties: dict[tuple[str, str], dict] = {}
    chunks = re.split(r"\n(?=[A-Za-z0-9_]+Group:)", text)
    ordered = []
    for chunk in chunks:
        header = re.match(r"([A-Za-z0-9_]+)Group:", chunk)
        if header:
            ordered.append((header.group(1), chunk))
    if len(ordered) != len(classes):
        raise SystemExit(f"trainer groups {len(ordered)} != classes {len(classes)}")
    for (stem, chunk), cls in zip(ordered, classes):
        ids = trainer_ids.get(cls, [])
        blocks = re.split(r"\n\s*db -1\b", chunk)[:-1]
        # The first split piece includes the group header; parties start at db "NAME"
        raw_parties = re.findall(
            r'db "([^"]*)@",\s*(TRAINERTYPE_\w+)\n(.*?)(?=\n\s*db -1\b)',
            chunk,
            re.S,
        )
        for index, (name, kind, body) in enumerate(raw_parties):
            if index >= len(ids):
                break
            mons = []
            for line in body.splitlines():
                line = strip_comment(line)
                match = re.match(r"db\s+(\d+)\s*,\s*(\w+)", line)
                if not match:
                    continue
                mons.append({"level": int(match.group(1)), "species": match.group(2)})
            label = name.rstrip("@")
            if not label or label == "?":
                suffix = ids[index]
                starter = suffix.split("_")[-1].title()
                label = f"Rival ({starter})"
            parties[(cls, ids[index])] = {"name": label, "kind": kind, "team": mons}
    return parties


def parse_marts(text: str, mart_ids: list[str]) -> dict[str, list[str]]:
    labels = re.findall(r"^\s*dw (Mart\w+)", text, re.M)
    bodies: dict[str, list[str]] = {}
    for match in re.finditer(r"^(Mart\w+):\n(.*?)(?=^Mart\w+:|\Z)", text, re.S | re.M):
        items = []
        for line in match.group(2).splitlines():
            line = strip_comment(line)
            item = re.match(r"db\s+(\w+)", line)
            if not item:
                continue
            symbol = item.group(1)
            if symbol == "-1" or symbol.isdigit():
                continue
            items.append(symbol)
        bodies[match.group(1)] = items
    out = {}
    for index, label in enumerate(labels):
        if index < len(mart_ids) and label in bodies:
            out[mart_ids[index]] = bodies[label]
    return out


def parse_fruit(text: str, fruit_ids: list[str]) -> dict[str, str]:
    symbols = re.findall(r"^\tdb\s+(\w+)", text, re.M)
    return {fruit_ids[i]: symbols[i] for i in range(min(len(fruit_ids), len(symbols)))}


def parse_wild(text: str, kind: str) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    if kind == "grass":
        parts = re.split(r"def_grass_wildmons\s+", text)[1:]
        for part in parts:
            map_id = part.split()[0]
            rows = re.findall(r"db\s+(\d+)\s*,\s*(\w+)", part.split("end_grass_wildmons")[0])
            if len(rows) < 21:
                continue
            times = ("morning", "day", "night")
            slots = []
            for time_index, time_name in enumerate(times):
                group = rows[time_index * 7 : (time_index + 1) * 7]
                by_species: dict[str, list[int]] = {}
                for level, species in group:
                    by_species.setdefault(species, []).append(int(level))
                for species, levels in by_species.items():
                    slots.append({
                        "time": time_name,
                        "species": species,
                        "min": min(levels),
                        "max": max(levels),
                    })
            out[map_id] = slots
    else:
        parts = re.split(r"def_water_wildmons\s+", text)[1:]
        for part in parts:
            map_id = part.split()[0]
            rows = re.findall(r"db\s+(\d+)\s*,\s*(\w+)", part.split("end_water_wildmons")[0])
            by_species: dict[str, list[int]] = {}
            for level, species in rows:
                by_species.setdefault(species, []).append(int(level))
            out[map_id] = [
                {"time": "surfing", "species": species, "min": min(levels), "max": max(levels)}
                for species, levels in by_species.items()
            ]
    return out


def rough_where(x: int | None, y: int | None, width: int, height: int) -> str:
    if x is None or y is None or width <= 0 or height <= 0:
        return "somewhere in this area"
    horiz = "west" if x < width / 3 else "east" if x > width * 2 / 3 else ""
    vert = "north" if y < height / 3 else "south" if y > height * 2 / 3 else ""
    if vert and horiz:
        return f"toward the {vert} {horiz}"
    if vert:
        return f"toward the {vert}"
    if horiz:
        return f"on the {horiz} side"
    return "near the middle of the area"


def function_bodies(text: str) -> dict[str, str]:
    bodies = {}
    matches = list(re.finditer(r"^(\w+):", text, re.M))
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        bodies[match.group(1)] = text[match.end() : end]
    return bodies


def parse_map(path: Path, map_id: str, width: int, height: int, fruit: dict[str, str]) -> dict:
    text = path.read_text(encoding="utf-8")
    bodies = function_bodies(text)
    items = []
    trainers = []
    npcs = []
    marts = []

    hidden_at = {}
    for raw in text.splitlines():
        line = strip_comment(raw)
        bg = re.match(
            r"bg_event\s+(\d+)\s*,\s*(\d+)\s*,\s*BGEVENT_ITEM\s*,\s*(\w+)",
            line,
        )
        if bg:
            hidden_at[bg.group(3)] = (int(bg.group(1)), int(bg.group(2)))

    objects = []
    for raw in text.splitlines():
        line = strip_comment(raw)
        obj = re.match(
            r"object_event\s+(\d+)\s*,\s*(\d+)\s*,\s*(\w+)\s*,.*?,\s*(OBJECTTYPE_\w+)\s*,\s*(\d+)\s*,\s*(\w+)",
            line,
        )
        if obj:
            objects.append({
                "x": int(obj.group(1)),
                "y": int(obj.group(2)),
                "sprite": obj.group(3),
                "kind": obj.group(4),
                "script": obj.group(6),
            })

    def add_item(symbol: str, kind: str, x, y, note: str = ""):
        items.append({
            "item": symbol,
            "kind": kind,
            "where": rough_where(x, y, width, height),
            "note": note,
        })

    for name, body in bodies.items():
        for symbol in re.findall(r"\bitemball\s+(\w+)", body):
            coords = next((o for o in objects if o["script"] == name), None)
            add_item(symbol, "ball", coords["x"] if coords else None, coords["y"] if coords else None)
        for symbol in re.findall(r"\bhiddenitem\s+(\w+)", body):
            xy = hidden_at.get(name)
            add_item(symbol, "hidden", xy[0] if xy else None, xy[1] if xy else None)
        for tree in re.findall(r"\bfruittree\s+(\w+)", body):
            berry = fruit.get(tree, "")
            coords = next((o for o in objects if o["script"] == name), None)
            if berry:
                add_item(berry, "tree", coords["x"] if coords else None, coords["y"] if coords else None)
        for symbol in re.findall(r"\b(?:verbosegiveitem|giveitem)\s+(\w+)", body):
            coords = next((o for o in objects if o["script"] == name), None)
            add_item(symbol, "gift", coords["x"] if coords else None, coords["y"] if coords else None)
        for species, level in re.findall(r"\bgivepoke\s+(\w+)\s*,\s*(\d+)", body):
            coords = next((o for o in objects if o["script"] == name), None)
            add_item(species, "pokemon", coords["x"] if coords else None, coords["y"] if coords else None, note=f"level {level}")
        for mart in re.findall(r"\bpokemart\s+\w+\s*,\s*(\w+)", body):
            marts.append(mart)
        found = re.findall(r"\b(?:trainer|loadtrainer)\s+(\w+)\s*,\s*(\w+)", body)
        starters = [row for row in found if row[1].endswith(("CHIKORITA", "CYNDAQUIL", "TOTODILE"))]
        chosen = starters or found[:1]
        coords = next((o for o in objects if o["script"] == name), None)
        where = rough_where(coords["x"], coords["y"], width, height) if coords else "in this area"
        phone = "askforphonenumber" in body
        for cls, tid in chosen:
            trainers.append({"class": cls, "id": tid, "where": where, "phone": phone})

    skip_sprites = {
        "SPRITE_POKE_BALL", "SPRITE_FRUIT_TREE", "SPRITE_ROCK", "SPRITE_BOULDER",
        "SPRITE_MONSTER",
    }
    for obj in objects:
        if obj["kind"] == "OBJECTTYPE_TRAINER" or obj["sprite"] in skip_sprites:
            continue
        body = bodies.get(obj["script"], "")
        tags = []
        if re.search(r"\b(?:verbosegiveitem|giveitem|givepoke)\b", body):
            tags.append("gift")
        if "askforphonenumber" in body:
            tags.append("phone")
        if "pokemart" in body:
            tags.append("shop")
        if re.search(r"\bspecial\s+MoveTutor\b", body):
            tags.append("tutor")
        if re.search(r"\bspecial\s+(?:DayCareMan|DayCareLady|GiveOddEgg)\b", body):
            tags.append("daycare")
        if not tags:
            continue
        npcs.append({
            "script": obj["script"],
            "tags": tags,
            "where": rough_where(obj["x"], obj["y"], width, height),
        })

    # Dedup items and trainers
    seen = set()
    uniq_items = []
    for item in items:
        key = (item["kind"], item["item"], item["where"], item.get("note", ""))
        if key in seen:
            continue
        seen.add(key)
        uniq_items.append(item)
    seen_t = set()
    uniq_trainers = []
    for trainer in trainers:
        key = (trainer["class"], trainer["id"], trainer["where"])
        if key in seen_t:
            continue
        seen_t.add(key)
        uniq_trainers.append(trainer)
    return {
        "items": uniq_items,
        "trainers": uniq_trainers,
        "npcs": npcs,
        "marts": list(dict.fromkeys(marts)),
    }


def main() -> int:
    repo = Path(sys.argv[1] if len(sys.argv) > 1 else os.environ.get("POKECRYSTAL_ROOT", ""))
    if not (repo / "maps").is_dir():
        print("Usage: build_guide.py /path/to/pokecrystal", file=sys.stderr)
        return 1
    commit = pinned_commit()
    head = (repo / ".git" / "HEAD").read_text(encoding="utf-8").strip() if False else ""
    # The caller is expected to have this commit checked out. Record it either way.
    sizes = parse_map_sizes(repo / "constants" / "map_constants.asm")
    trainer_ids = parse_trainer_ids(repo / "constants" / "trainer_constants.asm")
    classes = [
        name for name in re.findall(
            r"^trainerclass\s+(\w+)",
            "\n".join(strip_comment(line) for line in (repo / "constants" / "trainer_constants.asm").read_text(encoding="utf-8").splitlines()),
            re.M,
        )
        if name != "TRAINER_NONE"
    ]
    parties = parse_parties(
        (repo / "data" / "trainers" / "parties.asm").read_text(encoding="utf-8"),
        trainer_ids,
        classes,
    )
    mart_order = []
    for raw in (repo / "constants" / "mart_constants.asm").read_text(encoding="utf-8").splitlines():
        line = strip_comment(raw)
        if line.startswith("const MART_") and not line.startswith("const MARTTYPE_"):
            mart_order.append(line.split()[1])
    marts = parse_marts((repo / "data" / "items" / "marts.asm").read_text(encoding="utf-8"), mart_order)
    fruit_ids = [name for name in parse_consts(repo / "constants" / "script_constants.asm") if name.startswith("FRUITTREE_")]
    # const_def order is the table order; parse_consts dict loses order. Re-read in order.
    fruit_ids = []
    for raw in (repo / "constants" / "script_constants.asm").read_text(encoding="utf-8").splitlines():
        line = strip_comment(raw)
        if line.startswith("const FRUITTREE_"):
            fruit_ids.append(line.split()[1])
    fruit = parse_fruit((repo / "data" / "items" / "fruit_trees.asm").read_text(encoding="utf-8"), fruit_ids)
    if fruit.get("FRUITTREE_ROUTE_30_1") != "BERRY" or fruit.get("FRUITTREE_ROUTE_30_2") != "PSNCUREBERRY":
        raise SystemExit(f"fruit tree table did not line up: {fruit.get('FRUITTREE_ROUTE_30_1')} {fruit.get('FRUITTREE_ROUTE_30_2')}")
    wild = {}
    for filename, kind in (
        ("johto_grass.asm", "grass"),
        ("kanto_grass.asm", "grass"),
        ("johto_water.asm", "water"),
        ("kanto_water.asm", "water"),
    ):
        parsed = parse_wild((repo / "data" / "wild" / filename).read_text(encoding="utf-8"), kind)
        for map_id, slots in parsed.items():
            wild.setdefault(map_id, []).extend(slots)

    script_of = {}
    for raw in (repo / "data" / "maps" / "attributes.asm").read_text(encoding="utf-8").splitlines():
        line = strip_comment(raw)
        match = re.match(r"map_attributes\s+(\w+)\s*,\s*(\w+)\s*,", line)
        if match:
            script_of[match.group(2)] = match.group(1)

    names = load_species_names()
    steps_in = json.loads(STEPS_PATH.read_text(encoding="utf-8"))
    steps = []
    for step in steps_in:
        parsed_maps = []
        for map_id in step["maps"]:
            if map_id not in script_of:
                raise SystemExit(f"{step['id']}: unknown map {map_id}")
            script = script_of[map_id]
            path = repo / "maps" / f"{script}.asm"
            if not path.is_file():
                raise SystemExit(f"missing {path}")
            width, height = sizes.get(map_id, (0, 0))
            parsed = parse_map(path, map_id, width, height, fruit)
            for trainer in parsed["trainers"]:
                party = parties.get((trainer["class"], trainer["id"]))
                if not party:
                    raise SystemExit(f"no party for {trainer['class']} {trainer['id']} on {map_id}")
                trainer["name"] = party["name"]
                trainer["team"] = [
                    {"species": pretty_species(mon["species"], names), "level": mon["level"], "symbol": mon["species"]}
                    for mon in party["team"]
                ]
            for item in parsed["items"]:
                item["name"] = pretty_item(item["item"]) if item["kind"] != "pokemon" else pretty_species(item["item"], names)
            parsed["marts"] = [
                {"id": mart, "items": [pretty_item(item) for item in marts.get(mart, [])]}
                for mart in parsed["marts"]
            ]
            for mart in parsed["marts"]:
                if not mart["items"]:
                    raise SystemExit(f"empty mart {mart['id']} on {map_id}")
            parsed["wild"] = [
                {
                    "time": slot["time"],
                    "species": pretty_species(slot["species"], names),
                    "symbol": slot["species"],
                    "min": slot["min"],
                    "max": slot["max"],
                }
                for slot in wild.get(map_id, [])
            ]
            parsed["id"] = map_id
            parsed_maps.append(parsed)
        steps.append({
            "id": step["id"],
            "title": step["title"],
            "progress": step["progress"],
            "next": step["next"],
            "gates": step.get("gates", []),
            "maps": parsed_maps,
        })

    payload = {
        "source": {
            "name": "pret/pokecrystal",
            "commit": commit,
            "url": f"https://github.com/pret/pokecrystal/tree/{commit}",
        },
        "steps": steps,
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"steps": len(steps), "commit": commit, "out": str(OUT)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
