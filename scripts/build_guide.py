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
PROGRESS = ROOT / "app" / "data" / "progress.json"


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
    if text == "HP_UP":
        return "HP Up"
    if text == "EXP_SHARE":
        return "Exp. Share"
    if text.startswith("S_S_"):
        return "S.S. " + pretty_item(text[4:])
    if text.startswith("TM_"):
        prefix = "TM "
        text = text[3:]
    elif text.startswith("HM_"):
        prefix = "HM "
        text = text[3:]
    colors = {
        "BLU": "Blue", "YLW": "Yellow", "GRN": "Green", "WHT": "White",
        "BLK": "Black", "PNK": "Pink", "RED": "Red",
    }
    if text.endswith("_APRICORN"):
        color = text[: -len("_APRICORN")]
        return colors.get(color, color.title()) + " Apricorn"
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
    """Compass phrase. Event coordinates use tiles; y grows downward, so a small y is north."""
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


def end_phrase(x: int, y: int, width: int, height: int) -> str:
    horiz = "west side" if x < width / 3 else "east side" if x > width * 2 / 3 else ""
    vert = "north end" if y < height / 3 else "south end" if y > height * 2 / 3 else ""
    if vert and horiz:
        return f"{vert}, {horiz}"
    return vert or horiz or "middle"


PLACE_WORDS = {
    "MR": "Mr.",
    "POKEMONS": "Pokémon's",
    "POKEMON": "Pokémon",
    "POKECENTER": "Pokémon Center",
    "POKE": "Poké",
    "SS": "S.S.",
    "HM": "HM",
    "TM": "TM",
    "GS": "GS",
    "TV": "TV",
    "HP": "HP",
    "EXP": "Exp.",
    "HOUSE": "house",
    "LAB": "lab",
    "GATE": "gate",
    "MART": "Mart",
    "GYM": "Gym",
    "ROUTE": "Route",
    "TOWER": "Tower",
    "CAVE": "Cave",
    "WELL": "Well",
    "PATH": "Path",
    "DEN": "Den",
    "SHRINE": "Shrine",
    "CENTER": "Center",
    "DEPT": "Dept.",
    "STORE": "Store",
    "FLOOR": "floor",
    "ROOM": "room",
    "ROOMS": "rooms",
    "OUTSIDE": "outside",
    "INSIDE": "inside",
    "ENTRANCE": "entrance",
    "PORT": "port",
    "ISLAND": "Island",
    "FOREST": "Forest",
    "PARK": "Park",
    "CITY": "City",
    "TOWN": "Town",
    "PLATEAU": "Plateau",
    "FALLS": "Falls",
    "LAKE": "Lake",
    "RAGE": "Rage",
    "NATIONAL": "National",
    "UNION": "Union",
    "SPROUT": "Sprout",
    "BURNED": "Burned",
    "TIN": "Tin",
    "ICE": "Ice",
    "DARK": "Dark",
    "SLOWPOKE": "Slowpoke",
    "GOLDENROD": "Goldenrod",
    "CHERRYGROVE": "Cherrygrove",
    "ECRUTEAK": "Ecruteak",
    "BLACKTHORN": "Blackthorn",
    "CIANWOOD": "Cianwood",
    "MAHOGANY": "Mahogany",
    "OLIVINE": "Olivine",
    "VIOLET": "Violet",
    "AZALEA": "Azalea",
    "VERMILION": "Vermilion",
    "CELADON": "Celadon",
    "SAFFRON": "Saffron",
    "CERULEAN": "Cerulean",
    "PEWTER": "Pewter",
    "LAVENDER": "Lavender",
    "FUCHSIA": "Fuchsia",
    "VIRIDIAN": "Viridian",
    "CINNABAR": "Cinnabar",
    "PALLET": "Pallet",
    "INDIGO": "Indigo",
    "SILVER": "Silver",
    "WHIRL": "Whirl",
    "DAY": "Day",
    "CARE": "Care",
    "DANCE": "Dance",
    "THEATER": "Theatre",
    "MOVE": "Move",
    "DELETER": "Deleter",
    "DELETERS": "Deleter's",
    "PLAYERS": "Player's",
    "ELMS": "Elm's",
    "KURTS": "Kurt's",
    "BILLS": "Bill's",
    "GUIDE": "Guide",
    "GENTS": "Gent's",
    "FANS": "fan's",
    "FISHERS": "fisher's",
    "BERRY": "berry",
    "APRICORN": "apricorn",
    "UNDERGROUND": "Underground",
    "RADIO": "Radio",
    "LIGHTHOUSE": "Lighthouse",
    "PHARMACY": "pharmacy",
    "CAFE": "café",
    "GAME": "Game",
    "CORNER": "Corner",
    "MANSION": "Mansion",
    "ROOF": "roof",
    "NAME": "name",
    "RATER": "rater",
    "HAPPINESS": "happiness",
    "FLOWER": "flower",
    "SHOP": "shop",
    "BIKE": "bike",
    "SEAFOAM": "Seafoam",
    "MOUNT": "Mt.",
    "MT": "Mt.",
    "MORTAR": "Mortar",
    "MOON": "Moon",
    "ROCK": "Rock",
    "TUNNEL": "Tunnel",
    "DIGLETTS": "Diglett's",
    "VICTORY": "Victory",
    "ROAD": "Road",
    "RUINS": "Ruins",
    "ALPH": "Alph",
    "OF": "of",
    "ILEX": "Ilex",
    "TOHJO": "Tohjo",
    "NEW": "New",
    "BARK": "Bark",
    "LAKE": "Lake",
    "SOUTH": "south",
    "NORTH": "north",
    "EAST": "east",
    "WEST": "west",
    "SIDE": "side",
    "1F": "1F",
    "2F": "2F",
    "3F": "3F",
    "4F": "4F",
    "5F": "5F",
    "6F": "6F",
    "B1F": "B1F",
    "B2F": "B2F",
    "B3F": "B3F",
}


def readable_map(map_id: str) -> str:
    parts = map_id.split("_")
    if len(parts) >= 4 and parts[0] == "ROUTE" and parts[1].isdigit() and parts[-1] == "HOUSE":
        rest = " ".join(token_word(part) for part in parts[2:-1])
        return f"the {rest} house on Route {parts[1]}"
    words = [token_word(part) for part in parts]
    return " ".join(words)


def token_word(part: str) -> str:
    if part in PLACE_WORDS:
        return PLACE_WORDS[part]
    if part.isdigit():
        return part
    return part[:1].upper() + part[1:].lower()


def human_script(script: str) -> str:
    text = re.sub(r"(Script|Text)$", "", script)
    text = text.replace("_", " ")
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)
    text = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", text)
    text = re.sub(r"([A-Za-z])(\d)", r"\1 \2", text)
    text = re.sub(r"(\d[A-Z]?)([A-Z][a-z])", r"\1 \2", text)
    return re.sub(r"\s+", " ", text).strip()


def title_person(text: str) -> str:
    words = []
    for word in text.split(" "):
        if not word or word in {"&", "♂", "♀"}:
            words.append(word)
            continue
        if word.isupper():
            words.append(word[:1] + word[1:].lower())
        else:
            words.append(word)
    return " ".join(words)


def phrase_requirement(kind: str, symbol: str) -> str:
    if kind == "phone":
        return "after a phone rematch"
    if kind == "item":
        return f"if you have the {pretty_item(symbol)}"
    if kind == "flag" and symbol.endswith("BADGE"):
        badge = symbol.removeprefix("ENGINE_").removesuffix("BADGE").replace("_", " ").strip().title()
        return f"after the {badge} Badge"
    if kind == "flag" and symbol.startswith("ENGINE_FLYPOINT_"):
        place = symbol.removeprefix("ENGINE_FLYPOINT_").replace("_", " ").title()
        return f"after you can fly to {place}"
    if symbol == "EVENT_BEAT_ELITE_FOUR":
        return "after the Elite Four"
    if symbol.startswith("EVENT_CLEARED_"):
        place = symbol.removeprefix("EVENT_CLEARED_").replace("_", " ").title()
        return f"after {place} is cleared"
    apricorn = re.match(r"EVENT_GAVE_(?:KURT_)?([A-Z]+)_APRICORN$", symbol)
    if apricorn:
        return f"after giving a {pretty_item(apricorn.group(1) + '_APRICORN')}"
    if symbol.startswith("EVENT_SHOWED_") and "_TO_" in symbol:
        shown = symbol.removeprefix("EVENT_SHOWED_").split("_TO_")[0].replace("_", " ").title()
        return f"after {shown} was shown"
    if kind == "scene":
        return symbol
    readable = symbol
    for prefix in ("EVENT_", "ENGINE_", "PHONE_"):
        if readable.startswith(prefix):
            readable = readable[len(prefix):]
            break
    return "after " + readable.replace("_", " ").lower()


def function_bodies(text: str) -> dict[str, str]:
    bodies = {}
    matches = list(re.finditer(r"^(\w+):", text, re.M))
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        bodies[match.group(1)] = text[match.end() : end]
    return bodies


def body_lines(body: str) -> list[str]:
    return [strip_comment(line).strip() for line in body.splitlines()]


def label_regions(lines: list[str]) -> dict[str, tuple[int, int]]:
    labels = []
    for index, line in enumerate(lines):
        match = re.match(r"\.(\w+):?$", line)
        if match:
            labels.append((index, match.group(1)))
    regions = {}
    for index, (start, name) in enumerate(labels):
        end = labels[index + 1][0] if index + 1 < len(labels) else len(lines)
        regions[name] = (start, end)
    return regions


def local_requirements(lines: list[str], give_at: int) -> list[tuple[str, str]]:
    """Checks whose true branch contains this gift, and whose false branch does not."""
    regions = label_regions(lines)
    found = []
    for index, line in enumerate(lines):
        check = re.match(r"(checkitem|checkevent|checkflag)\s+(\w+)", line)
        if not check:
            continue
        jump_at = index + 1
        while jump_at < len(lines) and lines[jump_at] == "":
            jump_at += 1
        if jump_at >= len(lines):
            continue
        jump = re.match(r"(iftrue|iffalse)\s+\.?(\w+)", lines[jump_at])
        if not jump:
            continue
        region = regions.get(jump.group(2))
        if not region:
            continue
        start, end = region
        # A label you can fall into is the rest of the same conversation, not a later gate.
        prev = start - 1
        while prev >= 0 and lines[prev] == "":
            prev -= 1
        if prev < 0 or not re.match(r"(?:end|sjump|jump|ret)\b", lines[prev]):
            continue
        in_label = start <= give_at < end
        in_fall = jump_at < give_at < start
        if jump.group(1) == "iftrue":
            required = in_label and not in_fall
        else:
            required = in_fall and not in_label
        if not required:
            continue
        kind = {"checkitem": "item", "checkevent": "event", "checkflag": "flag"}[check.group(1)]
        symbol = check.group(2)
        if symbol.startswith("EVENT_GOT_") and jump.group(1) == "iftrue" and not in_label:
            continue
        found.append((kind, symbol))
    return found


def phone_rematch(lines: list[str], give_at: int) -> bool:
    if not any("askforphonenumber" in line for line in lines):
        return False
    rematch_at = None
    for index, line in enumerate(lines):
        if re.match(r"\.Rematch:$", line) or "READY_FOR_REMATCH" in line:
            rematch_at = index
            break
    return rematch_at is not None and give_at > rematch_at


def cross_requirements(bodies: dict[str, str]) -> dict[str, list[tuple[str, str]]]:
    """iftrue jumps from a check straight into another function."""
    reqs: dict[str, list[tuple[str, str]]] = {}
    for body in bodies.values():
        lines = body_lines(body)
        for index, line in enumerate(lines):
            check = re.match(r"(checkitem|checkevent|checkflag)\s+(\w+)", line)
            if not check:
                continue
            jump_at = index + 1
            while jump_at < len(lines) and lines[jump_at] == "":
                jump_at += 1
            if jump_at >= len(lines):
                continue
            jump = re.match(r"iftrue\s+(\w+)", lines[jump_at])
            if not jump or jump.group(1) not in bodies:
                continue
            symbol = check.group(2)
            kind = {"checkitem": "item", "checkevent": "event", "checkflag": "flag"}[check.group(1)]
            reqs.setdefault(jump.group(1), []).append((kind, symbol))
    return reqs


def scene_when(text: str, fn_name: str) -> str:
    scenes = re.findall(r"scene_script\s+\w+\s*,\s*(\w+)", text)
    first = scenes[0] if scenes else ""
    for scene, script in re.findall(r"coord_event\s+\d+\s*,\s*\d+\s*,\s*(\w+)\s*,\s*(\w+)", text):
        if script == fn_name and scene != first:
            rest = scene.removeprefix("SCENE_")
            words = []
            for token in rest.split("_"):
                words.append("GS" if token == "GS" else token.capitalize())
            # Drop a leading map-sized token; the remaining words are the scene.
            if len(words) > 3:
                words = words[1:]
            words = [word if word == "GS" else word.lower() for word in words]
            if words:
                words[0] = words[0].capitalize()
            return "during " + " ".join(words)
    return ""


def rival_loads(lines: list[str]) -> list[tuple[str, str, str]]:
    """(player starter, class, id) from the Elm-starter checks above each loadtrainer."""
    pending: dict[str, str] = {}
    mentioned: list[str] = []
    current = ""
    found = []
    starters = ("CHIKORITA", "CYNDAQUIL", "TOTODILE")
    for index, line in enumerate(lines):
        label = re.match(r"\.(\w+):?$", line)
        if label:
            current = pending.get(label.group(1), "")
        check = re.match(r"checkevent\s+EVENT_GOT_(CHIKORITA|CYNDAQUIL|TOTODILE)_FROM_ELM", line)
        if check:
            jump_at = index + 1
            while jump_at < len(lines) and lines[jump_at] == "":
                jump_at += 1
            if jump_at < len(lines):
                jump = re.match(r"iftrue\s+\.?(\w+)", lines[jump_at])
                if jump:
                    pending[jump.group(1)] = check.group(1).title()
                    mentioned.append(check.group(1))
        load = re.match(r"(?:trainer|loadtrainer)\s+(\w+)\s*,\s*(\w+)", line)
        if load and load.group(1) in {"RIVAL1", "RIVAL2"}:
            player = current
            if not player:
                missing = [name.title() for name in starters if name not in mentioned]
                player = missing[0] if len(missing) == 1 else ""
            found.append((player, load.group(1), load.group(2)))
    return found


def gift_when(reqs: list[tuple[str, str]], phone: bool, scene: str) -> str:
    if phone:
        return phrase_requirement("phone", "")
    if scene:
        return scene
    parts = []
    for kind, symbol in reqs:
        phrase = phrase_requirement(kind, symbol)
        if phrase not in parts:
            parts.append(phrase)
    return " and ".join(parts)


def parse_map(path: Path, map_id: str, tile_w: int, tile_h: int, fruit: dict[str, str], locate) -> dict:
    text = path.read_text(encoding="utf-8")
    bodies = function_bodies(text)
    jumped = cross_requirements(bodies)
    items = []
    trainers = []
    npcs = []
    marts = []
    elder_text = 'text "ELDER:' in text or "\n\ttext \"ELDER:" in text or "ELDER:" in text

    hidden_at = {}
    for raw in text.splitlines():
        line = strip_comment(raw)
        bg = re.match(r"bg_event\s+(\d+)\s*,\s*(\d+)\s*,\s*BGEVENT_ITEM\s*,\s*(\w+)", line)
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

    consts = re.findall(r"^\tconst (\w+)", text, re.M)
    paired = list(zip(consts, objects))

    def coords_for(name: str):
        return next((o for o in objects if o["script"] == name), None)

    gifts_by_fn: dict[str, list[dict]] = {}
    flags_by_fn: dict[str, list[str]] = {}
    for name, body in bodies.items():
        lines = body_lines(body)
        scene = scene_when(text, name)
        for index, line in enumerate(lines):
            item = re.search(r"\b(?:verbosegiveitem|giveitem|verbosegiveitemvar)\s+(\w+)", line)
            poke = re.search(r"\bgivepoke\s+(\w+)\s*,\s*(\d+)(?:\s*,\s*(\w+))?", line)
            if not item and not poke:
                continue
            reqs = local_requirements(lines, index) + jumped.get(name, [])
            when = gift_when(reqs, phone_rematch(lines, index), scene)
            if item:
                gifts_by_fn.setdefault(name, []).append({
                    "item": item.group(1), "kind": "item", "when": when, "note": "",
                })
            else:
                held = poke.group(3) or ""
                gifts_by_fn.setdefault(name, []).append({
                    "item": poke.group(1),
                    "kind": "pokemon",
                    "when": when,
                    "note": f"level {poke.group(2)}" + (f", holding {held}" if held else ""),
                })
        for flag in re.findall(r"\bsetflag\s+(ENGINE_(?:POKEDEX|POKEGEAR|MAP_CARD))\b", body):
            flags_by_fn.setdefault(name, []).append(flag)
        if re.search(r"\bspecial\s+GiveOddEgg\b", body):
            gifts_by_fn.setdefault(name, []).append({
                "item": "ODD_EGG", "kind": "item", "when": "", "note": "",
            })

    for name, body in bodies.items():
        for symbol in re.findall(r"\bitemball\s+(\w+)", body):
            coords = coords_for(name)
            items.append({
                "item": symbol,
                "kind": "ball",
                "where": locate(coords["x"], coords["y"]) if coords else locate(None, None),
                "note": "",
            })
        for symbol in re.findall(r"\bhiddenitem\s+(\w+)", body):
            xy = hidden_at.get(name)
            items.append({
                "item": symbol,
                "kind": "hidden",
                "where": locate(xy[0], xy[1]) if xy else locate(None, None),
                "note": "",
            })
        for tree in re.findall(r"\bfruittree\s+(\w+)", body):
            berry = fruit.get(tree, "")
            coords = coords_for(name)
            if berry and coords:
                items.append({
                    "item": berry,
                    "kind": "tree",
                    "where": locate(coords["x"], coords["y"]),
                    "note": "",
                })
        for mart in re.findall(r"\bpokemart\s+\w+\s*,\s*(\w+)", body):
            marts.append(mart)

        lines = body_lines(body)
        rivals = rival_loads(lines)
        phone = "askforphonenumber" in body
        loads = rivals or []
        if not loads:
            found = re.findall(r"\b(?:trainer|loadtrainer)\s+(\w+)\s*,\s*(\w+)", body)
            if found:
                loads = [("", found[0][0], found[0][1])]
        if not loads:
            continue
        coords = coords_for(name)
        if coords is None and any(row[1] in {"RIVAL1", "RIVAL2"} for row in loads):
            coords = next((obj for obj in objects if obj["sprite"] == "SPRITE_RIVAL"), None)
        where = locate(coords["x"], coords["y"]) if coords else locate(None, None)
        gifts = gifts_by_fn.get(name, [])
        for starter, cls, tid in loads:
            trainers.append({
                "class": cls,
                "id": tid,
                "where": where,
                "phone": phone,
                "starter": starter,
                "gifts": gifts,
                "script": name,
            })

    claimed = {trainer["script"] for trainer in trainers}

    def role_for(script: str, sprite: str, gifts: list[dict]) -> str:
        if sprite == "SPRITE_OAK" or "Oak" in script:
            return "oak"
        if "MrPokemon" in script or (map_id == "MR_POKEMONS_HOUSE" and sprite == "SPRITE_GENTLEMAN"):
            return "mr-pokemon"
        if sprite == "SPRITE_ELM" or "Elm" in script:
            return "elm"
        if sprite == "SPRITE_MOM" or script.startswith("Mom") or "MeetMom" in script:
            return "mom"
        if "GuideGent" in script:
            return "guide"
        if "Kurt" in script or sprite in {"SPRITE_KURT", "SPRITE_KURT_OUTSIDE"}:
            return "kurt"
        if "DayCareMan" in script or "GiveOddEgg" in script:
            return "daycare-man"
        if "DayCareLady" in script:
            return "daycare-lady"
        if "MoveTutor" in script:
            return "tutor"
        if sprite == "SPRITE_FISHING_GURU" or "FishingGuru" in script or script == "GoodRodGuru":
            return "fishing-guru"
        if map_id.endswith("BERRY_HOUSE") and any(gift["item"] == "BERRY" for gift in gifts):
            return "berry"
        if elder_text and any(gift["item"].startswith("HM_") for gift in gifts):
            return "elder"
        return ""

    def add_npc(script: str, sprite: str, x, y, gifts: list[dict], flags: list[str]):
        role = role_for(script, sprite, gifts)
        interesting = gifts or flags or role in {
            "mr-pokemon", "oak", "elm", "mom", "guide", "kurt", "elder", "daycare-man", "daycare-lady", "tutor", "berry", "fishing-guru",
        }
        if not interesting:
            return
        npcs.append({
            "script": script,
            "sprite": sprite,
            "role": role,
            "where": locate(x, y) if x is not None else locate(None, None),
            "gifts": gifts,
            "flags": flags,
        })

    skip_sprites = {"SPRITE_POKE_BALL", "SPRITE_FRUIT_TREE", "SPRITE_ROCK", "SPRITE_BOULDER", "SPRITE_MONSTER"}
    seen_roles = set()
    for obj in objects:
        if obj["sprite"] in skip_sprites:
            continue
        script = obj["script"]
        if script in claimed and role_for(script, obj["sprite"], gifts_by_fn.get(script, [])) != "elder":
            continue
        gifts = list(gifts_by_fn.get(script, []))
        flags = list(flags_by_fn.get(script, []))
        # Gifts in functions this object is jumped to, or that mention this sprite's person.
        for fn_name, fn_gifts in gifts_by_fn.items():
            if fn_name == script:
                continue
            body = bodies.get(script, "")
            if re.search(rf"\b(?:iftrue|iffalse|sjump|jump)\s+{fn_name}\b", body):
                target = bodies.get(fn_name, "")
                own = next((const for const, candidate in paired if candidate is obj), "")
                moved = re.findall(r"\b(?:moveobject|appear)\s+(\w+)", target)
                # The item belongs to the person the script moves on screen, not the trigger.
                if own and moved and own not in moved and any(name in consts for name in moved):
                    continue
                gifts.extend(fn_gifts)
        add_npc(script, obj["sprite"], obj["x"], obj["y"], gifts, flags)

    # Starters and story scenes whose script is not the object script.
    for fn_name in set(gifts_by_fn) | set(flags_by_fn):
        gifts = gifts_by_fn.get(fn_name, [])
        if fn_name in claimed:
            continue
        if any(npc["script"] == fn_name for npc in npcs):
            continue
        flags = flags_by_fn.get(fn_name, [])
        sprite = ""
        if "Elm" in fn_name or any(gift["kind"] == "pokemon" for gift in gifts):
            elm = next((obj for obj in objects if obj["sprite"] == "SPRITE_ELM"), None)
            if elm and any(npc["role"] == "elm" for npc in npcs):
                for npc in npcs:
                    if npc["role"] == "elm":
                        npc["gifts"].extend(gifts)
                continue
        if flags or role_for(fn_name, sprite, gifts):
            add_npc(fn_name, sprite, None, None, gifts, flags)

    # One Mom, one Elm, one Kurt.
    deduped = []
    seen_npc = set()
    for npc in npcs:
        key = (npc["role"] or npc["script"], npc["where"])
        if npc["role"] in {"mom", "elm", "kurt", "mr-pokemon", "oak", "guide"}:
            key = (npc["role"],)
        if key in seen_npc:
            # Merge gifts into the kept row.
            for kept in deduped:
                if (kept["role"] or kept["script"],) == key or (kept["role"] and kept["role"] == npc["role"]):
                    kept["gifts"].extend(npc["gifts"])
                    kept["flags"].extend(npc["flags"])
                    break
            continue
        seen_npc.add(key)
        deduped.append(npc)

    seen = set()
    uniq_items = []
    for item in items:
        key = (item["kind"], item["item"], item["where"])
        if key in seen:
            continue
        seen.add(key)
        uniq_items.append(item)
    seen_t = set()
    uniq_trainers = []
    for trainer in trainers:
        key = (trainer["class"], trainer["id"])
        if key in seen_t:
            continue
        seen_t.add(key)
        uniq_trainers.append(trainer)
    return {
        "items": uniq_items,
        "trainers": uniq_trainers,
        "npcs": deduped,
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
    script_to_id = {script: map_id for map_id, script in script_of.items()}

    class_lines = re.findall(r'^\s*li "(.*)"', (repo / "data" / "trainers" / "class_names.asm").read_text(encoding="utf-8"), re.M)
    if len(class_lines) != len(classes):
        raise SystemExit(f"class names {len(class_lines)} != classes {len(classes)}")
    class_names = {
        cls: title_person(line.replace("<PKMN>", "Pokémon").replace("#MON", "Pokémon").replace("#", "Poké "))
        for cls, line in zip(classes, class_lines)
    }

    env_by_script = {}
    for raw in (repo / "data" / "maps" / "maps.asm").read_text(encoding="utf-8").splitlines():
        match = re.match(r"\tmap (\w+), \w+, (\w+),", raw)
        if match:
            env_by_script[match.group(1)] = match.group(2)
    id_env = {map_id: env_by_script.get(script, "") for map_id, script in script_of.items()}

    incoming: dict[str, list[tuple[str, int, int]]] = {}
    for asm in (repo / "maps").glob("*.asm"):
        src = script_to_id.get(asm.stem)
        if not src:
            continue
        for raw in asm.read_text(encoding="utf-8").splitlines():
            line = strip_comment(raw)
            warp = re.match(r"warp_event\s+(\d+)\s*,\s*(\d+)\s*,\s*(\w+)", line)
            if warp:
                incoming.setdefault(warp.group(3), []).append((src, int(warp.group(1)), int(warp.group(2))))

    def outdoor_spot(map_id: str, prefer: set[str]):
        seen = {map_id}
        queue = [map_id]
        found = []
        depth = {map_id: 0}
        while queue:
            cur = queue.pop(0)
            for src, x, y in incoming.get(cur, []):
                if src in seen:
                    continue
                seen.add(src)
                depth[src] = depth[cur] + 1
                if id_env.get(src) in {"TOWN", "ROUTE"}:
                    found.append((depth[src], src not in prefer, src, x, y))
                else:
                    queue.append(src)
        if not found:
            return None
        found.sort()
        return found[0][2], found[0][3], found[0][4]

    def make_locate(map_id: str, prefer: set[str]):
        blocks_w, blocks_h = sizes.get(map_id, (0, 0))
        tile_w, tile_h = blocks_w * 2, blocks_h * 2
        env = id_env.get(map_id, "")
        area = readable_map(map_id)
        indoor = ""
        if env in {"INDOOR", "GATE"}:
            spot = outdoor_spot(map_id, prefer)
            if spot:
                src, x, y = spot
                src_w, src_h = sizes.get(src, (0, 0))
                indoor = f"in {area} ({end_phrase(x, y, src_w * 2, src_h * 2)} of {readable_map(src)})"
            else:
                indoor = f"in {area}"

        def locate(x, y):
            if indoor:
                return indoor
            compass = rough_where(x, y, tile_w, tile_h)
            if env in {"CAVE", "DUNGEON"}:
                return f"{compass} of {area}"
            return compass

        return locate

    names = load_species_names()

    def decorate_gifts(gifts: list[dict]) -> list[dict]:
        out = []
        seen = set()
        for gift in gifts:
            key = (gift["item"], gift.get("when", ""), gift.get("note", ""))
            if key in seen:
                continue
            seen.add(key)
            if gift["item"] == "ODD_EGG":
                label = "an Odd Egg"
            elif gift["kind"] == "pokemon":
                label = pretty_species(gift["item"], names)
            else:
                label = pretty_item(gift["item"])
            note = gift.get("note", "")
            if ", holding " in note:
                level, held = note.split(", holding ", 1)
                note = f"{level}, holding {pretty_item(held)}"
            out.append({
                "item": gift["item"],
                "name": label,
                "kind": gift["kind"],
                "when": gift.get("when", ""),
                "note": note,
            })
        return out

    flag_lines = {
        "ENGINE_POKEDEX": "Gives the Pokédex.",
        "ENGINE_POKEGEAR": "Gives the Pokégear.",
        "ENGINE_MAP_CARD": "Gives the Map Card.",
    }

    def gift_line(gifts: list[dict], flags: list[str], role: str) -> str:
        now = []
        later = []
        for gift in gifts:
            label = gift["name"]
            if gift["kind"] == "pokemon" and gift["note"]:
                label = f"{label} ({gift['note']})"
            if gift["when"]:
                later.append(f"Later: {label}, {gift['when']}.")
            else:
                now.append(label)
        parts = []
        if now:
            parts.append("Gives " + ", ".join(now) + ".")
        parts.extend(later)
        for flag in dict.fromkeys(flags):
            if flag in flag_lines and flag_lines[flag] not in parts:
                parts.append(flag_lines[flag])
        if role == "tutor" and not parts:
            parts.append("Teaches a move.")
        if role == "daycare-lady" and not parts:
            parts.append("Runs the Day-Care.")
        if role == "daycare-man" and not parts:
            parts.append("Runs the Day-Care.")
        return " ".join(parts)

    def person_name(npc: dict, map_id: str, map_script: str) -> str:
        role = npc["role"]
        if role == "berry":
            parent = map_id.removesuffix("_BERRY_HOUSE")
            return f"Berry man (house on {readable_map(parent)})"
        named = {
            "mr-pokemon": "Mr. Pokémon",
            "oak": "Prof. Oak",
            "elm": "Prof. Elm",
            "mom": "Mom",
            "guide": "Guide Gent",
            "kurt": "Kurt",
            "elder": "Elder (Sage Li)",
            "daycare-man": "Day-Care man",
            "daycare-lady": "Day-Care lady",
            "tutor": "Move tutor",
            "fishing-guru": "Fishing Guru",
        }.get(role)
        if named:
            return named
        script = npc.get("script") or ""
        if map_script and script.startswith(map_script) and script != map_script:
            script = script[len(map_script):]
        return human_script(script) or human_script(npc.get("script") or "")
    steps_in = json.loads(STEPS_PATH.read_text(encoding="utf-8"))
    checkpoints = [row["id"] for row in json.loads(PROGRESS.read_text(encoding="utf-8"))["checkpoints"]]
    previous = -1
    for step in steps_in:
        if step["progress"] not in checkpoints:
            raise SystemExit(f"{step['id']} progress {step['progress']} is not a checkpoint")
        at = checkpoints.index(step["progress"])
        if at < previous:
            raise SystemExit(
                f"{step['id']} progress {step['progress']} goes backward from checkpoint index {previous}"
            )
        previous = at
    steps = []
    for step in steps_in:
        parsed_maps = []
        prefer = set(step["maps"])
        for map_id in step["maps"]:
            if map_id not in script_of:
                raise SystemExit(f"{step['id']}: unknown map {map_id}")
            script = script_of[map_id]
            path = repo / "maps" / f"{script}.asm"
            if not path.is_file():
                raise SystemExit(f"missing {path}")
            locate = make_locate(map_id, prefer)
            parsed = parse_map(path, map_id, 0, 0, fruit, locate)
            for trainer in parsed["trainers"]:
                party = parties.get((trainer["class"], trainer["id"]))
                if not party:
                    raise SystemExit(f"no party for {trainer['class']} {trainer['id']} on {map_id}")
                class_label = class_names.get(trainer["class"], title_person(trainer["class"]))
                if trainer.get("starter"):
                    trainer["name"] = f"Rival (you chose {trainer['starter']})"
                else:
                    person = title_person(party["name"]) if party["name"] not in {"", "?"} else ""
                    if not person or person.lower() == class_label.lower():
                        trainer["name"] = class_label
                    else:
                        trainer["name"] = f"{class_label} {person}"
                trainer["team"] = [
                    {"species": pretty_species(mon["species"], names), "level": mon["level"], "symbol": mon["species"]}
                    for mon in party["team"]
                ]
                trainer["gifts"] = decorate_gifts(trainer.get("gifts", []))
                trainer["line"] = gift_line(trainer["gifts"], [], "")
                trainer.pop("script", None)
            for item in parsed["items"]:
                item["name"] = pretty_item(item["item"]) if item["kind"] != "pokemon" else pretty_species(item["item"], names)
            for npc in parsed["npcs"]:
                npc["gifts"] = decorate_gifts(npc.get("gifts", []))
                npc["name"] = person_name(npc, map_id, script)
                npc["line"] = gift_line(npc["gifts"], npc.get("flags", []), npc.get("role", ""))
                npc.pop("sprite", None)
                npc.pop("role", None)
                npc.pop("flags", None)
                npc.pop("script", None)
            parsed["npcs"] = [npc for npc in parsed["npcs"] if npc.get("line")]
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
        built = {
            "id": step["id"],
            "title": step["title"],
            "progress": step["progress"],
            "next": step["next"],
            "gates": step.get("gates", []),
            "mapIds": [row["id"] for row in parsed_maps],
            "maps": parsed_maps,
        }
        steps.append(built)

    from map_walk import StepWalker, World
    world = World(repo)
    for index, built in enumerate(steps):
        try:
            walked = StepWalker(world, sizes, script_of, steps, index, fruit).build()
        except Exception as exc:
            walked = {
                "reachedExit": False,
                "tools": [],
                "lines": [{"text": f"The path could not be built from the map data ({exc.__class__.__name__}: {exc}).", "ref": None}],
            }
        built["walk"] = walked["lines"]
        built["reachedExit"] = walked.get("goalReached", walked["reachedExit"])
        built["goalReached"] = walked.get("goalReached", False)
        built["goal"] = walked.get("goal", "")
        built["walkTools"] = walked.get("tools", [])
    for built in steps:
        built.pop("mapIds", None)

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
