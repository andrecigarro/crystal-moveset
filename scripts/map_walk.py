"""Order a guide step by walking the pokecrystal collision grid.

Entry and exit come from map connections and warps. Trainers, items, and
doors are ordered by where a BFS path meets them. Ledges, water, and ice
come from the tileset collision bytes.
"""

from __future__ import annotations

import re
from collections import deque
from pathlib import Path

from build_guide import readable_map, strip_comment

DIRS = ((0, -1, "north"), (0, 1, "south"), (-1, 0, "west"), (1, 0, "east"))
HOP = {
    "HOP_RIGHT": (1, 0),
    "HOP_LEFT": (-1, 0),
    "HOP_UP": (0, -1),
    "HOP_DOWN": (0, 1),
    "HOP_DOWN_RIGHT": (1, 1),
    "HOP_DOWN_LEFT": (-1, 1),
    "HOP_UP_RIGHT": (1, -1),
    "HOP_UP_LEFT": (-1, -1),
}
FACING = {
    "SPRITEMOVEDATA_STANDING_DOWN": (0, 1),
    "SPRITEMOVEDATA_STANDING_UP": (0, -1),
    "SPRITEMOVEDATA_STANDING_LEFT": (-1, 0),
    "SPRITEMOVEDATA_STANDING_RIGHT": (1, 0),
    "SPRITEMOVEDATA_SPINRANDOM_SLOW": None,
    "SPRITEMOVEDATA_SPINRANDOM_FAST": None,
    "SPRITEMOVEDATA_WALK_LEFT_RIGHT": None,
    "SPRITEMOVEDATA_WALK_UP_DOWN": None,
}


def _consts(path: Path, prefix: str) -> dict[str, int]:
    out = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = strip_comment(raw)
        match = re.match(rf"DEF {prefix}(\w+)\s+EQU\s+\$([0-9A-Fa-f]+)", line)
        if match:
            out[prefix + match.group(1)] = int(match.group(2), 16)
        match = re.match(rf"const {prefix}(\w+)", line)
        if match and prefix + match.group(1) not in out:
            pass
    return out


class World:
    def __init__(self, repo: Path):
        self.repo = repo
        self.perms = self._permissions()
        self.coll_of = self._collision_files()
        self.blocks: dict[str, list[tuple[str, str, str, str]]] = {}
        self.tileset_of: dict[str, str] = {}
        self.palette_of: dict[str, str] = {}
        self.blk_of: dict[str, Path] = {}
        self._maps_meta()
        self._block_files()
        self.grids: dict[str, dict] = {}

    def _permissions(self) -> list[str]:
        perms = []
        for raw in (self.repo / "data" / "collision" / "collision_permissions.asm").read_text(encoding="utf-8").splitlines():
            line = strip_comment(raw)
            match = re.search(r"\bdb\s+(\w+)", line)
            if match and perms or (match and "TILE" in match.group(1)):
                token = match.group(1)
                if token in {"LAND_TILE", "WATER_TILE", "WALL_TILE"}:
                    perms.append(token)
        return perms

    def _collision_files(self) -> dict[str, Path]:
        text = (self.repo / "gfx" / "tilesets.asm").read_text(encoding="utf-8")
        found = {}
        pending = []
        for raw in text.splitlines():
            label = re.match(r"(Tileset\w+)Coll::", raw.strip())
            if label:
                pending.append(label.group(1).lower())
            include = re.search(r'INCLUDE "([^"]+_collision\.asm)"', raw)
            if include and pending:
                for name in pending:
                    found[name] = self.repo / include.group(1)
                pending = []
        return found

    def _maps_meta(self) -> None:
        for raw in (self.repo / "data" / "maps" / "maps.asm").read_text(encoding="utf-8").splitlines():
            match = re.match(r"\tmap (\w+), (TILESET_\w+), \w+, \w+, \w+, \w+, (PALETTE_\w+),", raw)
            if match:
                script, tileset, palette = match.groups()
                self.tileset_of[script] = tileset
                self.palette_of[script] = palette

    def _block_files(self) -> None:
        pending = []
        for raw in (self.repo / "data" / "maps" / "blocks.asm").read_text(encoding="utf-8").splitlines():
            label = re.match(r"(\w+)_Blocks:", strip_comment(raw))
            if label:
                pending.append(label.group(1))
            include = re.search(r'INCBIN "([^"]+)"', raw)
            if include and pending:
                for name in pending:
                    self.blk_of[name] = self.repo / include.group(1)
                pending = []

    def coll_names(self, script: str) -> list[tuple[str, str, str, str]]:
        tileset = self.tileset_of.get(script, "")
        # TILESET_POKECOM_CENTER -> TilesetPokecomCenter, with a few asm spellings.
        parts = tileset.removeprefix("TILESET_").split("_")
        key = ("Tileset" + "".join(part.capitalize() for part in parts)).lower()
        aliases = {
            "tilesetpokecomcenter": "tilesetpokecomcenter",
            "tilesetpokecenter": "tilesetpokecenter",
        }
        path = self.coll_of.get(key) or self.coll_of.get(aliases.get(key, ""))
        if path is None:
            for label, candidate in self.coll_of.items():
                if key in label:
                    path = candidate
                    break
        if path is None:
            raise KeyError(script + " " + tileset)
        if str(path) not in self.blocks:
            quads = []
            for raw in path.read_text(encoding="utf-8").splitlines():
                line = strip_comment(raw)
                match = re.match(r"tilecoll\s+(\w+)\s*,\s*(\w+)\s*,\s*(\w+)\s*,\s*(\w+)", line)
                if match:
                    quads.append(match.groups())
            self.blocks[str(path)] = quads
        return self.blocks[str(path)]

    def grid(self, map_id: str, script: str, width: int, height: int) -> dict:
        if map_id in self.grids:
            return self.grids[map_id]
        blk_path = self.blk_of.get(script, self.repo / "maps" / f"{script}.blk")
        blk = blk_path.read_bytes()
        quads = self.coll_names(script)
        consts = _consts(self.repo / "constants" / "collision_constants.asm", "COLL_")
        tw, th = width * 2, height * 2
        names = [""] * (tw * th)
        if len(blk) != width * height:
            raise RuntimeError(f"{map_id} blk {len(blk)} != {width}*{height}")
        for index, block in enumerate(blk):
            bx, by = index % width, index // width
            if block >= len(quads):
                continue
            for corner, token in enumerate(quads[block]):
                key = token if token.startswith("COLL_") else "COLL_" + token
                value = consts.get(key)
                if value is None:
                    continue
                perm = self.perms[value] if value < len(self.perms) else "WALL_TILE"
                dx, dy = ((0, 0), (1, 0), (0, 1), (1, 1))[corner]
                cell = (by * 2 + dy) * tw + (bx * 2 + dx)
                names[cell] = token
                # stash permission in a parallel list via prefix
                names[cell] = token + "|" + perm
        text = (self.repo / "maps" / f"{script}.asm").read_text(encoding="utf-8")
        self.grids[map_id] = {"w": tw, "h": th, "cells": names, "text": text, "script": script, "map": map_id}
        return self.grids[map_id]


def cell_kind(grid: dict, x: int, y: int) -> tuple[str, str]:
    if x < 0 or y < 0 or x >= grid["w"] or y >= grid["h"]:
        return "WALL", "WALL_TILE"
    raw = grid["cells"][y * grid["w"] + x]
    if not raw:
        return "WALL", "WALL_TILE"
    name, perm = raw.split("|", 1)
    return name, perm


def is_cut(name: str) -> bool:
    return "CUT" in name


def is_water(name: str, perm: str) -> bool:
    return perm == "WATER_TILE" or "WATER" in name or "WHIRLPOOL" in name or "WATERFALL" in name


def is_ice(name: str) -> bool:
    return name.startswith("ICE")


def hop_of(name: str):
    return HOP.get(name)


def passable(name: str, perm: str, tools: set[str]) -> bool:
    if perm == "WALL_TILE":
        return "Cut" in tools and is_cut(name)
    if is_water(name, perm):
        if "WATERFALL" in name:
            return "Waterfall" in tools
        if "WHIRLPOOL" in name:
            return "Whirlpool" in tools
        return "Surf" in tools
    return perm == "LAND_TILE"


def parse_warps(text: str) -> list[dict]:
    warps = []
    for raw in text.splitlines():
        line = strip_comment(raw)
        match = re.match(r"warp_event\s+(\d+)\s*,\s*(\d+)\s*,\s*(\w+)\s*,\s*(\d+)", line)
        if match:
            warps.append({
                "x": int(match.group(1)),
                "y": int(match.group(2)),
                "dest": match.group(3),
                "index": int(match.group(4)),
                "hole": "hole" in raw.lower(),
            })
    return warps


def parse_objects(text: str) -> list[dict]:
    rows = []
    for raw in text.splitlines():
        line = strip_comment(raw)
        match = re.match(
            r"object_event\s+(\d+)\s*,\s*(\d+)\s*,\s*(\w+)\s*,\s*(\w+)\s*,.*?,\s*(OBJECTTYPE_\w+)\s*,\s*(\d+)\s*,\s*(\w+)",
            line,
        )
        if match:
            rows.append({
                "x": int(match.group(1)),
                "y": int(match.group(2)),
                "sprite": match.group(3),
                "move": match.group(4),
                "kind": match.group(5),
                "sight": int(match.group(6)),
                "script": match.group(7),
            })
    return rows


def connections_of(repo: Path) -> dict[str, list[tuple[str, str]]]:
    current = None
    out: dict[str, list[tuple[str, str]]] = {}
    for raw in (repo / "data" / "maps" / "attributes.asm").read_text(encoding="utf-8").splitlines():
        line = strip_comment(raw)
        match = re.match(r"map_attributes\s+\w+\s*,\s*(\w+)", line)
        if match:
            current = match.group(1)
            out.setdefault(current, [])
        link = re.match(r"connection\s+(north|south|east|west)\s*,\s*\w+\s*,\s*(\w+)", line)
        if link and current:
            out[current].append((link.group(1), link.group(2)))
    return out


def script_index(repo: Path) -> dict[str, str]:
    out = {}
    for raw in (repo / "data" / "maps" / "attributes.asm").read_text(encoding="utf-8").splitlines():
        line = strip_comment(raw)
        match = re.match(r"map_attributes\s+(\w+)\s*,\s*(\w+)", line)
        if match:
            out[match.group(2)] = match.group(1)
    return out


class StepWalker:
    def __init__(self, world: World, sizes: dict, script_of: dict, steps: list[dict], index: int, fruit: dict):
        self.world = world
        self.sizes = sizes
        self.script_of = script_of
        self.steps = steps
        self.fruit = fruit
        self.step = steps[index]
        self.maps = set(self.step["mapIds"])
        earlier = {m for s in steps[:index] for m in s["mapIds"]}
        later = {m for s in steps[index + 1 :] for m in s["mapIds"]}
        self.earlier = earlier
        self.later = later
        self.links = connections_of(world.repo)
        self.grids = {}
        self.warps = {}
        for map_id in self.step["mapIds"]:
            script = script_of[map_id]
            w, h = sizes[map_id]
            try:
                self.grids[map_id] = world.grid(map_id, script, w, h)
            except (OSError, KeyError, RuntimeError):
                continue
            self.warps[map_id] = parse_warps(self.grids[map_id]["text"])
        self.maps = set(self.grids)

    def tools_for(self, tools: set[str]):
        return tools

    def walkable(self, map_id: str, x: int, y: int, tools: set[str]) -> bool:
        name, perm = cell_kind(self.grids[map_id], x, y)
        return passable(name, perm, tools)

    def arrive(self, src_map: str, warp: dict) -> tuple[str, int, int] | None:
        dest = warp["dest"]
        if dest not in self.warps:
            return None
        others = self.warps[dest]
        index = warp["index"] - 1
        if index < 0 or index >= len(others):
            return None
        landed = others[index]
        return dest, landed["x"], landed["y"]

    def neighbors(self, map_id: str, x: int, y: int, tools: set[str], use_warps: bool):
        grid = self.grids[map_id]
        for dx, dy, _name in DIRS:
            nx, ny = x + dx, y + dy
            if nx < 0 or ny < 0 or nx >= grid["w"] or ny >= grid["h"]:
                side = {(0, -1): "north", (0, 1): "south", (-1, 0): "west", (1, 0): "east"}[(dx, dy)]
                opposite = {"north": "south", "south": "north", "east": "west", "west": "east"}[side]
                for link_side, dest in self.links.get(map_id, []):
                    if link_side != side or dest not in self.grids:
                        continue
                    cells = self._inward(dest, opposite, tools)
                    if not cells:
                        continue
                    landed = min(cells, key=lambda cell: abs(cell[1] - x) + abs(cell[2] - y))
                    yield landed[0], landed[1], landed[2], "connection"
                continue
            name, perm = cell_kind(grid, nx, ny)
            if not passable(name, perm, tools):
                continue
            hop = hop_of(name)
            if hop and hop != (dx, dy) and not (hop[0] == dx and hop[1] == dy):
                continue
            if is_ice(name):
                cx, cy = nx, ny
                while True:
                    tx, ty = cx + dx, cy + dy
                    if tx < 0 or ty < 0 or tx >= grid["w"] or ty >= grid["h"]:
                        break
                    tname, tperm = cell_kind(grid, tx, ty)
                    if not passable(tname, tperm, tools):
                        break
                    cx, cy = tx, ty
                    if not is_ice(tname):
                        break
                yield map_id, cx, cy, "ice"
            else:
                yield map_id, nx, ny, "walk"
        if not use_warps:
            return
        for warp in self.warps.get(map_id, []):
            if abs(warp["x"] - x) + abs(warp["y"] - y) != 0:
                continue
            arrived = self.arrive(map_id, warp)
            if not arrived:
                continue
            dest, ax, ay = arrived
            if dest not in self.maps:
                continue
            yield dest, ax, ay, "hole" if warp["hole"] else "warp"

    def bfs(self, start, goals: set[tuple], tools: set[str], use_warps: bool):
        if start in goals:
            return [start]
        queue = deque([start])
        prev = {start: None}
        while queue:
            map_id, x, y = queue.popleft()
            for nmap, nx, ny, _how in self.neighbors(map_id, x, y, tools, use_warps):
                nxt = (nmap, nx, ny)
                if nxt in prev:
                    continue
                prev[nxt] = (map_id, x, y)
                if nxt in goals or (nmap, nx, ny) in goals:
                    path = [nxt]
                    while prev[path[-1]] is not None:
                        path.append(prev[path[-1]])
                    path.reverse()
                    return path
                queue.append(nxt)
        return None

    def _inward(self, map_id: str, side: str, tools: set[str]):
        grid = self.grids[map_id]
        depth = 10
        if side == "north":
            ys = range(0, min(depth, grid["h"]))
            cells = [(map_id, x, y) for y in ys for x in range(grid["w"])]
        elif side == "south":
            ys = range(max(0, grid["h"] - depth), grid["h"])
            cells = [(map_id, x, y) for y in ys for x in range(grid["w"])]
        elif side == "west":
            xs = range(0, min(depth, grid["w"]))
            cells = [(map_id, x, y) for x in xs for y in range(grid["h"])]
        else:
            xs = range(max(0, grid["w"] - depth), grid["w"])
            cells = [(map_id, x, y) for x in xs for y in range(grid["h"])]
        return [cell for cell in cells if self.walkable(cell[0], cell[1], cell[2], tools)]

    def border(self, map_id: str, side: str, tools: set[str]) -> list[tuple[str, int, int]]:
        grid = self.grids[map_id]
        cells = []
        if side == "north":
            cells = [(map_id, x, 0) for x in range(grid["w"])]
        elif side == "south":
            cells = [(map_id, x, grid["h"] - 1) for x in range(grid["w"])]
        elif side == "west":
            cells = [(map_id, 0, y) for y in range(grid["h"])]
        elif side == "east":
            cells = [(map_id, grid["w"] - 1, y) for y in range(grid["h"])]
        return [cell for cell in cells if self.walkable(cell[0], cell[1], cell[2], tools)]

    def outside_warps(self):
        rows = []
        for map_id, warps in self.warps.items():
            for warp in warps:
                if warp["dest"] not in self.maps:
                    rows.append((map_id, warp))
        return rows

    def entry_exit(self, tools: set[str]):
        # Outdoor: walk off a connection toward an earlier map, leave toward a later one.
        entry_side = None
        exit_side = None
        entry_map = None
        exit_map = None
        entry_from = ""
        exit_to = ""
        conns = []
        for map_id in self.step["mapIds"]:
            for side, dest in self.links.get(map_id, []):
                conns.append((map_id, side, dest))
        if conns:
            entry = next((row for row in conns if row[2] in self.earlier), None)
            if entry is None:
                entry = next((row for row in conns if row[1] == "south"), conns[0])
            exit_row = next((row for row in conns if row[2] in self.later and row != entry), None)
            if exit_row is None:
                exit_row = next((row for row in conns if row[1] != entry[1]), None)
            if exit_row is None:
                opposite = {"north": "south", "south": "north", "east": "west", "west": "east"}[entry[1]]
                exit_row = (entry[0], opposite, "")
            entry_map, entry_side, entry_from = entry
            exit_map, exit_side, exit_to = exit_row
            if not exit_to:
                exit_to = "the next area"
        if entry_side and exit_side:
            starts = self._inward(entry_map, entry_side, tools)
            goals = set(self._inward(exit_map, exit_side, tools))
            if starts and goals:
                return starts, goals, entry_from, exit_to, False
        outside = self.outside_warps()
        entries = [(m, w) for m, w in outside if w["dest"] in self.earlier]
        if not entries:
            entries = list(outside)
        exits = [(m, w) for m, w in outside if w["dest"] in self.later and (m, w) not in entries]
        if not exits:
            exits = [(m, w) for m, w in outside if (m, w) not in entries]
        if entries and exits:
            start = self._stand(entries[0][0], entries[0][1]["x"], entries[0][1]["y"], tools)
            goals = {self._stand(m, w["x"], w["y"], tools) for m, w in exits}
            return [start], goals, entries[0][1]["dest"], exits[0][1]["dest"], True
        if entries:
            start = self._stand(entries[0][0], entries[0][1]["x"], entries[0][1]["y"], tools)
            return [start], set(), entries[0][1]["dest"], "", True
        return [], set(), "", "", True

    def _stand(self, map_id: str, x: int, y: int, tools: set[str]):
        if self.walkable(map_id, x, y, tools):
            return (map_id, x, y)
        for dx, dy, _name in DIRS:
            nx, ny = x + dx, y + dy
            if self.walkable(map_id, nx, ny, tools):
                return (map_id, nx, ny)
        return (map_id, x, y)

    def events(self):
        rows = []
        parsed = {m["id"]: m for m in self.step["maps"]}
        for map_id, grid in self.grids.items():
            text = grid["text"]
            bodies = {}
            matches = list(re.finditer(r"^(\w+):", text, re.M))
            for i, match in enumerate(matches):
                end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
                bodies[match.group(1)] = text[match.end():end]
            objects = parse_objects(text)
            for obj in objects:
                if obj["kind"] == "OBJECTTYPE_TRAINER" or "trainer " in bodies.get(obj["script"], ""):
                    load = re.search(r"(?:trainer|loadtrainer)\s+(\w+)\s*,\s*(\w+)", bodies.get(obj["script"], ""))
                    if not load:
                        continue
                    name = obj["script"]
                    for trainer in parsed.get(map_id, {}).get("trainers", []):
                        if trainer["class"] == load.group(1) and trainer["id"] == load.group(2):
                            name = trainer["name"]
                            break
                    team = ""
                    for trainer in parsed.get(map_id, {}).get("trainers", []):
                        if trainer["id"] == load.group(2):
                            team = ", ".join(f"{mon['species']} Lv{mon['level']}" for mon in trainer["team"])
                            break
                    facing = FACING.get(obj["move"])
                    sight = []
                    if facing and obj["sight"]:
                        for step in range(1, obj["sight"] + 1):
                            sight.append((obj["x"] + facing[0] * step, obj["y"] + facing[1] * step))
                    rows.append({
                        "map": map_id, "x": obj["x"], "y": obj["y"], "type": "trainer",
                        "class": load.group(1), "id": load.group(2), "name": name, "team": team,
                        "sight": sight, "phone": any(t.get("phone") and t["id"] == load.group(2) for t in parsed.get(map_id, {}).get("trainers", [])),
                    })
            for raw in text.splitlines():
                line = strip_comment(raw)
                hidden = re.match(r"bg_event\s+(\d+)\s*,\s*(\d+)\s*,\s*BGEVENT_ITEM\s*,\s*(\w+)", line)
                if hidden:
                    rows.append({
                        "map": map_id, "x": int(hidden.group(1)), "y": int(hidden.group(2)),
                        "type": "item", "item": self._hidden_item(bodies, hidden.group(3)), "kind": "hidden",
                    })
            for obj in objects:
                body = bodies.get(obj["script"], "")
                ball = re.search(r"\bitemball\s+(\w+)", body)
                if ball:
                    rows.append({"map": map_id, "x": obj["x"], "y": obj["y"], "type": "item", "item": ball.group(1), "kind": "ball"})
                tree = re.search(r"\bfruittree\s+(\w+)", body)
                if tree and self.fruit.get(tree.group(1)):
                    rows.append({
                        "map": map_id, "x": obj["x"], "y": obj["y"], "type": "item",
                        "item": self.fruit[tree.group(1)], "kind": "tree",
                    })
            for raw in text.splitlines():
                line = strip_comment(raw)
                coord = re.match(r"coord_event\s+(\d+)\s*,\s*(\d+)\s*,\s*\w+\s*,\s*(\w+)", line)
                if not coord:
                    continue
                body = bodies.get(coord.group(3), "")
                loads = re.findall(r"loadtrainer\s+(\w+)\s*,\s*(\w+)", body)
                if not loads:
                    continue
                # One battle, the three starter variants share this spot.
                variants = []
                for trainer in parsed.get(map_id, {}).get("trainers", []):
                    if any(trainer["class"] == cls and trainer["id"] == tid for cls, tid in loads):
                        team = ", ".join(f"{mon['species']} Lv{mon['level']}" for mon in trainer["team"])
                        variants.append(f"{trainer['name']}: {team}")
                rows.append({
                    "map": map_id, "x": int(coord.group(1)), "y": int(coord.group(2)),
                    "type": "trainer", "class": loads[0][0], "id": loads[0][1],
                    "name": "Rival", "team": " | ".join(variants), "sight": [(int(coord.group(1)), int(coord.group(2)))],
                    "phone": False, "forced_spot": True,
                })
        return rows

    def _hidden_item(self, bodies, fn_name: str) -> str:
        body = bodies.get(fn_name, "")
        match = re.search(r"\bhiddenitem\s+(\w+)", body)
        return match.group(1) if match else fn_name

    def build(self) -> dict:
        tools: set[str] = set()
        note = ""
        path = None
        entry_from = exit_to = ""
        use_warps = True
        for extra in (
            set(),
            {"Cut"},
            {"Surf"},
            {"Cut", "Surf"},
            {"Surf", "Waterfall"},
            {"Surf", "Whirlpool"},
            {"Surf", "Waterfall", "Whirlpool"},
            {"Cut", "Surf", "Waterfall", "Whirlpool"},
        ):
            starts, goals, entry_from, exit_to, use_warps = self.entry_exit(extra)
            if not starts:
                continue
            if not goals:
                goals = self._farthest_goal(starts[0], extra, use_warps)
                exit_to = exit_to or "the end of this area"
            best = None
            reached = []
            for start in starts:
                if use_warps:
                    found = self._tour(start, goals, extra, True) or self.bfs(start, goals, extra, True)
                else:
                    found = self.bfs(start, goals, extra, False)
                if found:
                    reached.append(found)
            if reached and not use_warps:
                mid = sorted(start[1] for start in starts)[len(starts) // 2]
                reached.sort(key=lambda found: (abs(found[0][1] - mid), len(found)))
                best = reached[0]
            elif reached:
                best = min(reached, key=len)
            if best:
                path = best
                tools = extra
                break
        extra_parts = []
        if not path:
            parts = self._components(set())
            if parts:
                path, entry_from = parts[0]
                exit_to = exit_to or "the end of this area"
                extra_parts = parts[1:]
        if not path:
            return {
                "reachedExit": False,
                "tools": [],
                "lines": [{
                    "text": "No on-foot path from the entry to the exit is in the collision data for this step.",
                    "ref": None,
                }],
            }
        if tools:
            note = "This route uses " + " and ".join(sorted(tools)) + ", from the tile collision."
        dark = any(self.world.palette_of.get(self.script_of[m], "") == "PALETTE_DARK" for m in self.maps)
        lines = self._narrate(path, entry_from, exit_to)
        for extra_path, extra_from in extra_parts:
            lines.append({"text": f"Another entrance, from {readable_map(extra_from)}.", "ref": None})
            lines.extend(self._narrate(extra_path, "", "the end of this area"))
        if note:
            lines.insert(0, {"text": note, "ref": None})
        if dark:
            lines.insert(0, {"text": "The map palette is dark, so Flash is needed to see.", "ref": None})
        return {"reachedExit": True, "tools": sorted(tools), "lines": lines}

    def _components(self, tools: set[str]):
        covered = set()
        parts = []
        for map_id in self.step["mapIds"]:
            if map_id in covered or map_id not in self.grids:
                continue
            outs = [warp for warp in self.warps.get(map_id, []) if warp["dest"] not in self.maps]
            if not outs:
                continue
            start = self._stand(map_id, outs[0]["x"], outs[0]["y"], tools)
            goals = self._farthest_goal(start, tools, True)
            path = self.bfs(start, goals, tools, True)
            if not path:
                continue
            parts.append((path, outs[0]["dest"]))
            covered.update(cell[0] for cell in path)
        return parts

    def _farthest_goal(self, start, tools, use_warps):
        queue = deque([start])
        dist = {start: 0}
        while queue:
            node = queue.popleft()
            for nmap, nx, ny, _how in self.neighbors(node[0], node[1], node[2], tools, use_warps):
                nxt = (nmap, nx, ny)
                if nxt in dist:
                    continue
                dist[nxt] = dist[node] + 1
                queue.append(nxt)
        if not dist:
            return {start}
        farthest = max(dist, key=dist.get)
        return {farthest}

    def _tour(self, start, goals, tools, use_warps):
        # Visit every other map in the step, then the exit. Warps only, so a
        # house is a detour instead of a requirement to leave the route.
        remaining = set(self.maps)
        remaining.discard(start[0])
        path = [start]
        pos = start
        guard = 0
        while remaining and guard < len(self.maps) + 2:
            guard += 1
            warp_goals = []
            for src, warps in self.warps.items():
                if src in remaining:
                    continue
                for warp in warps:
                    if warp["dest"] in remaining:
                        warp_goals.append((src, warp["x"], warp["y"], warp))
            if not warp_goals:
                break
            best = None
            best_warp = None
            for src, x, y, warp in warp_goals:
                found = self.bfs(pos, {(src, x, y)}, tools, True)
                if found and (best is None or len(found) < len(best)):
                    best = found
                    best_warp = warp
            if not best or not best_warp:
                break
            path.extend(best[1:])
            arrived = self.arrive(path[-1][0], best_warp)
            if not arrived:
                break
            pos = arrived
            path.append(pos)
            remaining.discard(pos[0])
        final = self.bfs(pos, set(goals), tools, True)
        if not final:
            # The exit may be a border on the map we started on.
            final = self.bfs(pos, set(goals), tools, use_warps)
        if not final:
            return None
        path.extend(final[1:])
        return path

    def _narrate(self, path, entry_from, exit_to) -> list[dict]:
        lines = []
        if entry_from:
            lines.append({"text": f"Enter from {readable_map(entry_from)}.", "ref": None})
        events = self.events()
        used = set()
        # Index path cells for quick lookup.
        at = {}
        for index, cell in enumerate(path):
            at.setdefault(cell, index)
        ordered = []
        for event in events:
            spot = (event["map"], event["x"], event["y"])
            best = None
            forced = False
            if event.get("sight"):
                for sx, sy in event["sight"]:
                    key = (event["map"], sx, sy)
                    if key in at and (best is None or at[key] < best):
                        best = at[key]
                        forced = True
            if best is None:
                # Closest path cell on the same map.
                for index, cell in enumerate(path):
                    if cell[0] != event["map"]:
                        continue
                    dist = abs(cell[1] - event["x"]) + abs(cell[2] - event["y"])
                    if best is None or dist < best[0]:
                        best = (dist, index)
                if best is None:
                    continue
                dist, index = best
                best = index
                event = dict(event)
                event["detour"] = dist
            else:
                event = dict(event)
                event["detour"] = 0
            event["at"] = best
            event["forced"] = forced or event.get("forced_spot", False)
            ident = (event["type"], event.get("id"), event.get("item"), event["map"], event["x"], event["y"])
            if ident in used:
                continue
            used.add(ident)
            ordered.append(event)
        ordered.extend(self._door_events(path))
        ordered.sort(key=lambda row: (row["at"], row.get("detour", 0)))
        cursor = 0
        for event in ordered:
            chunk = path[cursor:event["at"] + 1]
            lines.extend(self._moves(chunk))
            lines.append(self._event_line(event))
            cursor = event["at"]
        if cursor < len(path) - 1:
            lines.extend(self._moves(path[cursor:]))
        if exit_to and exit_to.startswith("the "):
            lines.append({"text": "Stop here. This is as far as the walkable path goes.", "ref": None})
        elif exit_to:
            lines.append({"text": f"Leave toward {readable_map(exit_to)}.", "ref": None})
        # Map changes along the path that the event list did not mention.
        return [line for line in lines if line.get("text")]

    def _moves(self, chunk) -> list[dict]:
        if len(chunk) < 2:
            return []
        out = []
        run_dir = None
        run_n = 0
        prev = chunk[0]
        for cell in chunk[1:]:
            if cell[0] != prev[0]:
                if run_n:
                    out.append({"text": self._run_text(run_dir, run_n), "ref": None})
                    run_dir, run_n = None, 0
                how = "Continue"
                for warp in self.warps.get(prev[0], []):
                    if warp["x"] == prev[1] and warp["y"] == prev[2] and warp["dest"] == cell[0]:
                        how = "Hole down" if warp["hole"] else self._warp_word(prev[0], prev[1], prev[2])
                        break
                into = "into" if how == "Continue" else "to"
                out.append({"text": f"{how} {into} {readable_map(cell[0])}.", "ref": None})
                prev = cell
                continue
            direction = None
            if cell[2] < prev[2]:
                direction = "north"
            elif cell[2] > prev[2]:
                direction = "south"
            elif cell[1] < prev[1]:
                direction = "west"
            elif cell[1] > prev[1]:
                direction = "east"
            if direction == run_dir:
                run_n += 1
            else:
                if run_n:
                    out.append({"text": self._run_text(run_dir, run_n), "ref": None})
                run_dir, run_n = direction, 1
            prev = cell
        if run_n:
            out.append({"text": self._run_text(run_dir, run_n), "ref": None})
        return out

    def _run_text(self, direction: str, count: int) -> str:
        if count >= 4:
            return f"Go {direction} about {count} steps."
        if count == 1:
            return f"Go {direction} one step."
        return f"Go {direction} {count} steps."

    def _warp_word(self, map_id: str, x: int, y: int) -> str:
        name, _perm = cell_kind(self.grids[map_id], x, y)
        if "LADDER" in name:
            return "Ladder"
        if "STAIR" in name:
            return "Stairs"
        if "DOOR" in name or "CAVE" in name:
            return "Door"
        if "WARP_CARPET" in name:
            return "Exit"
        if "PIT" in name:
            return "Hole"
        return "Warp"

    def _door_events(self, path) -> list[dict]:
        visited = {cell[0] for cell in path}
        rows = []
        seen = set()
        for map_id, warps in self.warps.items():
            if map_id not in visited:
                continue
            for warp in warps:
                dest = warp["dest"]
                if dest not in self.step["mapIds"] or dest in visited or dest in seen:
                    continue
                best = None
                for index, cell in enumerate(path):
                    if cell[0] != map_id:
                        continue
                    dist = abs(cell[1] - warp["x"]) + abs(cell[2] - warp["y"])
                    if best is None or dist < best[0]:
                        best = (dist, index)
                if not best or best[0] > 30:
                    continue
                seen.add(dest)
                inside = self._inside_line(dest)
                rows.append({
                    "type": "door", "map": map_id, "x": warp["x"], "y": warp["y"],
                    "at": best[1], "detour": best[0], "forced": False,
                    "dest": dest, "inside": inside,
                })
        return rows

    def _inside_line(self, map_id: str) -> str:
        parsed = next((row for row in self.step["maps"] if row["id"] == map_id), None)
        if not parsed:
            return ""
        bits = []
        for npc in parsed.get("npcs", []):
            if npc.get("line"):
                bits.append(f"{npc['name']}: {npc['line']}")
        for item in parsed.get("items", []):
            bits.append(f"{item['name']} ({item['kind']})")
        return " ".join(bits[:4])

    def _event_line(self, event: dict) -> dict:
        if event["type"] == "door":
            text = f"Door into {readable_map(event['dest'])}."
            if event.get("inside"):
                text += " " + event["inside"]
            return {"text": text, "ref": None}
        if event["type"] == "trainer":
            if event.get("forced"):
                where = "on the path, so the battle starts"
            elif event.get("detour", 0) > 1:
                where = f"off the path, about {event['detour']} steps aside"
            else:
                where = "beside the path"
            phone = " He gives his phone number." if event.get("phone") else ""
            team = f" {event['team']}." if event.get("team") else ""
            ref = {"type": "trainer", "class": event.get("class"), "id": event.get("id")}
            return {"text": f"{event['name']} is {where}.{team}{phone}", "ref": ref}
        item = event.get("item") or "item"
        from build_guide import pretty_item
        label = pretty_item(item) if not item.startswith("FRUITTREE") else item
        if event.get("kind") == "tree":
            # The fruit table is applied in the guide; keep the tree id if the berry name is unknown here.
            label = pretty_item(item)
        kind = {"hidden": "hidden", "ball": "item ball", "tree": "tree"}.get(event.get("kind"), "item")
        detour = ""
        if event.get("detour", 0) > 0:
            detour = f" Detour about {event['detour']} steps."
        return {
            "text": f"{label} ({kind}) is here.{detour}",
            "ref": {"type": "item", "item": item, "map": event["map"]},
        }
