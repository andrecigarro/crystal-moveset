#!/usr/bin/env python3
"""Extract Crystal evolutions from pret/pokecrystal evos_attacks.asm.

Nothing is hand-entered. Species ids match the disassembly constants, which
are the National Dex numbers Crystal uses. Pass the repo root as argv[1]
or set POKECRYSTAL_ROOT.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "app" / "data" / "evolutions.json"

COMMIT = "96e5274b540c3b7f82be6622c18b6c419ea81f72"
SOURCE = (
    "https://github.com/pret/pokecrystal/blob/"
    + COMMIT
    + "/data/pokemon/evos_attacks.asm"
)


def parse_consts(path: Path) -> dict[str, int]:
    value = None
    out: dict[str, int] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split(";", 1)[0].strip()
        if line.startswith("const_def"):
            parts = line.split()
            value = int(parts[1]) if len(parts) > 1 else 0
            continue
        if line.startswith("const ") and value is not None:
            name = line.split()[1]
            out[name] = value
            value += 1
    return out


def slug(name: str) -> str:
    return name.lower().replace("_", "-")


def collapsed_species(species: dict[str, int]) -> dict[str, int]:
    """Labels drop underscores: NidoranF, MrMime, FarfetchD, HoOh."""
    out: dict[str, int] = {}
    for name, sid in species.items():
        if sid < 1 or sid > 251:
            continue
        out[name.replace("_", "")] = sid
    return out


def parse_evos(text: str, species: dict[str, int]) -> dict[str, list[dict]]:
    by_label = collapsed_species(species)
    evos: dict[str, list[dict]] = {}
    name = None
    rows: list[dict] = []
    for raw in text.splitlines():
        line = raw.split(";", 1)[0].strip()
        match = re.fullmatch(r"([A-Za-z0-9_]+)EvosAttacks:", line)
        if match:
            if name in by_label:
                evos[str(by_label[name])] = rows
            name = match.group(1).upper().replace("_", "")
            rows = []
            continue
        if name not in by_label or not line.startswith("db "):
            continue
        parts = [part.strip() for part in line[3:].split(",")]
        head = parts[0]
        if head == "0":
            evos[str(by_label[name])] = rows
            name = None
            rows = []
            continue
        into_key = parts[-1].replace("_", "")
        into = by_label.get(into_key)
        if into is None:
            raise SystemExit(f"Unknown evolution target in: {line}")
        if head == "EVOLVE_LEVEL":
            rows.append({"method": "level", "level": int(parts[1]), "into": into})
        elif head == "EVOLVE_ITEM":
            rows.append({"method": "item", "item": slug(parts[1]), "into": into})
        elif head == "EVOLVE_TRADE":
            held = None if parts[1] == "-1" else slug(parts[1])
            rows.append({"method": "trade", "item": held, "into": into})
        elif head == "EVOLVE_HAPPINESS":
            when = {"TR_ANYTIME": "anytime", "TR_MORNDAY": "morning-day", "TR_NITE": "night"}[parts[1]]
            rows.append({"method": "happiness", "when": when, "into": into})
        elif head == "EVOLVE_STAT":
            compare = {
                "ATK_GT_DEF": "attack-greater",
                "ATK_LT_DEF": "attack-less",
                "ATK_EQ_DEF": "attack-equal",
            }[parts[2]]
            rows.append({
                "method": "stat",
                "level": int(parts[1]),
                "compare": compare,
                "into": into,
            })
        else:
            raise SystemExit(f"Unknown evolution line: {line}")
    if name in by_label:
        evos[str(by_label[name])] = rows
    missing = [sid for sid in range(1, 252) if str(sid) not in evos]
    if missing:
        raise SystemExit(f"Missing evolutions for species ids {missing}")
    return evos


def main() -> int:
    repo = Path(sys.argv[1] if len(sys.argv) > 1 else os.environ.get("POKECRYSTAL_ROOT", ""))
    if not repo.is_dir():
        print("Usage: build_evolutions.py /path/to/pokecrystal", file=sys.stderr)
        return 1
    species = parse_consts(repo / "constants" / "pokemon_constants.asm")
    text = (repo / "data" / "pokemon" / "evos_attacks.asm").read_text(encoding="utf-8")
    evos = parse_evos(text, species)
    if evos.get("155") != [{"method": "level", "level": 14, "into": 156}]:
        raise SystemExit(f"Cyndaquil evolution parse failed: {evos.get('155')}")
    if evos.get("156") != [{"method": "level", "level": 36, "into": 157}]:
        raise SystemExit(f"Quilava evolution parse failed: {evos.get('156')}")
    payload = {
        "source": {
            "name": "pret/pokecrystal data/pokemon/evos_attacks.asm",
            "url": SOURCE,
            "commit": COMMIT,
        },
        "bySpeciesId": evos,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"species": len(evos), "out": str(OUT)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
