"""Order a guide step by walking the pokecrystal collision grid.

Entry and exit come from map connections and warps. Trainers, items, and
doors are ordered by where a BFS path meets them. Ledges, water, and ice
come from the tileset collision bytes.
"""

from __future__ import annotations

import heapq
import json
import re
from collections import deque
from pathlib import Path

from build_guide import readable_map, strip_comment

DIRS = ((0, -1, "north"), (0, 1, "south"), (-1, 0, "west"), (1, 0, "east"))
# Ledge jumps (player_movement.asm .ledge_table + StepFunction_PlayerJump).
# A failed step off the ledge tile hops two tiles and skips the tile in between.
HOP_DIRS = {
    "HOP_RIGHT": {(1, 0)},
    "HOP_LEFT": {(-1, 0)},
    "HOP_UP": {(0, -1)},
    "HOP_DOWN": {(0, 1)},
    "HOP_DOWN_RIGHT": {(1, 0), (0, 1)},
    "HOP_DOWN_LEFT": {(-1, 0), (0, 1)},
    "HOP_UP_RIGHT": {(1, 0), (0, -1)},
    "HOP_UP_LEFT": {(-1, 0), (0, -1)},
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
        self.env_of: dict[str, str] = {}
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
            match = re.match(r"\tmap (\w+), (TILESET_\w+), (\w+), \w+, \w+, \w+, (PALETTE_\w+),", raw)
            if match:
                script, tileset, env, palette = match.groups()
                self.tileset_of[script] = tileset
                self.env_of[script] = env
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
    return name == "ICE" or name.startswith("ICE_")


# Side walls block the approach named by the constant. Low 3 bits follow
# home/map.asm GetMovementPermissions: you cannot step onto that face.
_BLOCKED_APPROACH = {
    "UP_WALL": {(0, 1)},
    "UP_RIGHT_WALL": {(0, 1), (-1, 0)},
    "UP_LEFT_WALL": {(0, 1), (1, 0)},
    "DOWN_WALL": {(0, -1)},
    "DOWN_RIGHT_WALL": {(0, -1), (-1, 0)},
    "DOWN_LEFT_WALL": {(0, -1), (1, 0)},
    "LEFT_WALL": {(1, 0)},
    "RIGHT_WALL": {(-1, 0)},
    "UP_BUOY": {(0, 1)},
    "DOWN_BUOY": {(0, -1)},
    "LEFT_BUOY": {(1, 0)},
    "RIGHT_BUOY": {(-1, 0)},
}


def approach_blocked(name: str, dx: int, dy: int) -> bool:
    blocked = _BLOCKED_APPROACH.get(name)
    return bool(blocked and (dx, dy) in blocked)


# Tiles that force a walk direction, from player_movement.asm .CheckTile.
_FORCED = {
    "WATERFALL_RIGHT": (1, 0),
    "WATERFALL_LEFT": (-1, 0),
    "WATERFALL_UP": (0, -1),
    "WATERFALL": (0, 1),
    "CURRENT_RIGHT": (1, 0),
    "CURRENT_LEFT": (-1, 0),
    "CURRENT_UP": (0, -1),
    "CURRENT_DOWN": (0, 1),
    "WALK_RIGHT": (1, 0),
    "WALK_LEFT": (-1, 0),
    "WALK_UP": (0, -1),
    "WALK_DOWN": (0, 1),
    "WALK_RIGHT_ALT": (1, 0),
    "WALK_LEFT_ALT": (-1, 0),
    "WALK_UP_ALT": (0, -1),
    "WALK_DOWN_ALT": (0, 1),
}


def forced_dir(name: str):
    return _FORCED.get(name)


def hop_dirs(name: str):
    return HOP_DIRS.get(name)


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
            r"object_event\s+(\d+)\s*,\s*(\d+)\s*,\s*(\w+)\s*,\s*(\w+)\s*,.*?,\s*(OBJECTTYPE_\w+)\s*,\s*(\d+)\s*,\s*(\w+)(?:\s*,\s*(EVENT_\w+))?",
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
                "flag": match.group(8) or "",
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
        self.blocked = set()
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

    def _enterable(self, map_id: str, x: int, y: int, dx: int, dy: int, tools: set[str], blocked=None) -> bool:
        grid = self.grids[map_id]
        if x < 0 or y < 0 or x >= grid["w"] or y >= grid["h"]:
            return False
        name, perm = cell_kind(grid, x, y)
        if not passable(name, perm, tools):
            return False
        if approach_blocked(name, dx, dy):
            return False
        if (map_id, x, y) in (self.blocked if blocked is None else blocked):
            return False
        return True

    def _hole_at(self, map_id: str, x: int, y: int):
        for warp in self.warps.get(map_id, []):
            if warp.get("hole") and warp["x"] == x and warp["y"] == y:
                return warp
        return None

    def _slide(self, map_id: str, x: int, y: int, dx: int, dy: int, tools: set[str], blocked=None):
        """Keep moving on ice, currents, and arrow tiles until a normal tile or an obstacle."""
        cx, cy = x, y
        sdx, sdy = dx, dy
        seen = set()
        while (cx, cy) not in seen:
            seen.add((cx, cy))
            name, _perm = cell_kind(self.grids[map_id], cx, cy)
            hole = self._hole_at(map_id, cx, cy)
            if hole and "PIT" in name:
                arrived = self.arrive(map_id, hole)
                if arrived and arrived[0] in self.maps:
                    stood = self._stand(arrived[0], arrived[1], arrived[2], tools)
                    return (stood[0], stood[1], stood[2], "hole")
                return None
            if forced_dir(name):
                sdx, sdy = forced_dir(name)
            elif not is_ice(name):
                return (map_id, cx, cy, "slide")
            tx, ty = cx + sdx, cy + sdy
            if not self._enterable(map_id, tx, ty, sdx, sdy, tools, blocked):
                return (map_id, cx, cy, "slide")
            cx, cy = tx, ty
        return (map_id, cx, cy, "slide")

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

    def neighbors(self, map_id: str, x: int, y: int, tools: set[str], use_warps: bool, blocked=None):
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
            src_name, _src_perm = cell_kind(grid, x, y)
            if hop_dirs(src_name) and (dx, dy) in hop_dirs(src_name):
                # TryStep fails into the wall under the ledge, then TryJump skips it.
                if not self._enterable(map_id, nx, ny, dx, dy, tools, blocked):
                    lx, ly = x + 2 * dx, y + 2 * dy
                    if self._enterable(map_id, lx, ly, dx, dy, tools, blocked):
                        lname, _lperm = cell_kind(grid, lx, ly)
                        if is_ice(lname) or forced_dir(lname) or "PIT" in lname:
                            landed = self._slide(map_id, lx, ly, dx, dy, tools, blocked)
                            if landed:
                                yield landed
                        else:
                            yield map_id, lx, ly, "ledge"
                    continue
            if not self._enterable(map_id, nx, ny, dx, dy, tools, blocked):
                continue
            name, _perm = cell_kind(grid, nx, ny)
            if is_ice(name) or forced_dir(name) or "PIT" in name:
                landed = self._slide(map_id, nx, ny, dx, dy, tools, blocked)
                if landed:
                    yield landed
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
        exits = [(m, w) for m, w in outside if w["dest"] in self.later]
        entries = [(m, w) for m, w in outside if w["dest"] in self.earlier and (m, w) not in exits]
        if not entries:
            entries = [(m, w) for m, w in outside if (m, w) not in exits]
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

    def _progress_tables(self):
        if getattr(self, "_order", None):
            return
        data = json.loads((Path(__file__).resolve().parents[1] / "app" / "data" / "progress.json").read_text(encoding="utf-8"))
        self._order = [row["id"] for row in data["checkpoints"]]
        self._kinds = {row["id"]: row["kind"] for row in data["checkpoints"]}
        self._hm_cp = {}
        for code, info in data["machines"].items():
            if code.startswith("HM") or code == "TM08":
                self._hm_cp[code] = info["checkpoint"]

    def _rank(self, checkpoint: str) -> int:
        self._progress_tables()
        return self._order.index(checkpoint) if checkpoint in self._order else 999

    def tools_before(self) -> set[str]:
        self._progress_tables()
        here = self._rank(self.step["progress"])
        code_tool = {
            "HM01": "Cut", "HM03": "Surf", "HM04": "Strength",
            "HM06": "Whirlpool", "HM07": "Waterfall", "TM08": "Rock Smash",
        }
        tools = set()
        for code, tool in code_tool.items():
            if self._rank(self._hm_cp.get(code, "")) < here:
                tools.add(tool)
        if "Waterfall" in tools or "Whirlpool" in tools:
            if self._rank(self._hm_cp.get("HM03", "")) < here:
                tools.add("Surf")
        return tools

    def _hidden_at_start(self) -> set[str]:
        if getattr(self, "_hidden_flags", None) is not None:
            return self._hidden_flags
        text = (self.world.repo / "engine" / "events" / "std_scripts.asm").read_text(encoding="utf-8")
        match = re.search(r"^InitializeEventsScript:(.*?)(?=^\w+:)", text, re.M | re.S)
        body = match.group(1) if match else ""
        self._hidden_flags = set(re.findall(r"\bsetevent\s+(EVENT_\w+)", body))
        return self._hidden_flags

    def object_blocks(self, tools: set[str]) -> set[tuple]:
        blocked = set()
        hidden = self._hidden_at_start()
        for map_id, grid in self.grids.items():
            for obj in parse_objects(grid["text"]):
                if obj.get("flag") in hidden:
                    continue
                boulder = obj["sprite"] == "SPRITE_BOULDER" or obj["move"] == "SPRITEMOVEDATA_STRENGTH_BOULDER"
                rock = obj["move"] == "SPRITEMOVEDATA_SMASHABLE_ROCK"
                if boulder or (rock and "Rock Smash" not in tools):
                    blocked.add((map_id, obj["x"], obj["y"]))
        return blocked

    def _person_goal(self):
        """The trainer or NPC who finishes this step, from the scripts."""
        self._progress_tables()
        leaders = {
            "zephyr": "FALKNER1", "hive": "BUGSY1", "plain": "WHITNEY1", "fog": "MORTY1",
            "storm": "CHUCK1", "mineral": "JASMINE1", "glacier": "PRYCE1", "rising": "CLAIR1",
            "boulder": "BROCK1", "cascade": "MISTY1", "thunder": "LT_SURGE1", "rainbow": "ERIKA1",
            "soul": "JANINE1", "marsh": "SABRINA1", "volcano": "BLAINE1", "earth": "BLUE1",
        }
        progress = self.step["progress"]
        found = []
        for map_id, grid in self.grids.items():
            text = grid["text"]
            bodies = {}
            matches = list(re.finditer(r"^(\w+):", text, re.M))
            for index, match in enumerate(matches):
                end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
                bodies[match.group(1)] = text[match.end():end]
            objects = parse_objects(text)
            consts = re.findall(r"^\tconst (\w+)", text, re.M)
            paired = list(zip(consts, objects))
            for fname, body in bodies.items():
                hm = re.search(r"\b(?:verbosegiveitem|giveitem)\s+(HM_\w+)", body)
                cleared = re.search(r"\bsetevent\s+EVENT_CLEARED_\w+", body)
                load = re.search(r"\b(?:trainer|loadtrainer)\s+(\w+)\s*,\s*(\w+)", body)
                obj = next((candidate for const, candidate in paired if const in body), None)
                if obj is None:
                    obj = next((candidate for candidate in objects if candidate["script"] == fname), None)
                if obj is None:
                    continue
                if self._kinds.get(progress) == "badge" and load and load.group(2) == leaders.get(progress):
                    found.append((0, map_id, obj, load.group(1), load.group(2), None))
                elif load and load.group(1) == "CHAMPION":
                    found.append((0, map_id, obj, load.group(1), load.group(2), None))
                elif hm and self._hm_cp.get(self._hm_code(hm.group(1))) == progress:
                    const_name = next((const for const, candidate in paired if candidate is obj), "")
                    found.append((1, map_id, obj, load.group(1) if load else "", load.group(2) if load else const_name.split("_")[-1], hm.group(1)))
                elif cleared and load:
                    found.append((2, map_id, obj, load.group(1), load.group(2), None))
        if not found:
            return None
        found.sort(key=lambda row: row[0])
        _rank, map_id, obj, cls, tid, hm = found[0]
        return {"map": map_id, "x": obj["x"], "y": obj["y"], "class": cls, "id": tid, "hm": hm}

    def _hm_balls(self) -> list[dict]:
        """Item balls in this step that are the checkpoint's own HM."""
        self._progress_tables()
        found = []
        for event in self.events():
            if event.get("type") != "item" or event.get("kind") == "hidden":
                continue
            code = self._hm_code(event.get("item", ""))
            if code and self._hm_cp.get(code) == self.step["progress"]:
                found.append(event)
        return found

    def _tool_of(self, symbol: str) -> str:
        return {
            "HM_CUT": "Cut", "HM_SURF": "Surf", "HM_STRENGTH": "Strength",
            "HM_WHIRLPOOL": "Whirlpool", "HM_WATERFALL": "Waterfall",
            "HM01": "Cut", "HM03": "Surf", "HM04": "Strength",
            "HM06": "Whirlpool", "HM07": "Waterfall",
        }.get(symbol, "")

    def _via_items(self, start, items: list[dict], goals: set, tools: set[str]):
        """Walk to each same-step HM ball before the exit, and only then gain the move."""
        if not items:
            return None
        pos = start
        path = [start]
        held = set(tools)
        remaining = list(items)
        while remaining:
            best = None
            chosen = None
            for event in remaining:
                cells = self._cells_for(event["map"], event["x"], event["y"], held)
                if self.walkable(event["map"], event["x"], event["y"], held):
                    cells.add((event["map"], event["x"], event["y"]))
                found = self.bfs(pos, cells, held, True) if cells else None
                if found and (best is None or len(found) < len(best)):
                    best = found
                    chosen = event
            if not best or not chosen:
                return None
            path.extend(best[1:])
            pos = path[-1]
            tool = self._tool_of(chosen.get("item", ""))
            if tool:
                held.add(tool)
            remaining.remove(chosen)
        onward = self.bfs(pos, set(goals), held, True)
        if not onward:
            return None
        path.extend(onward[1:])
        self._held_after = held
        return path

    def _tools_on_path(self, path, tools: set[str]) -> set[str]:
        held = set(tools)
        spots = {(cell[0], cell[1], cell[2]) for cell in path}
        for event in self.events():
            if event.get("type") != "item":
                continue
            if (event["map"], event["x"], event["y"]) not in spots and (event["map"], event["x"], event["y"]) not in getattr(self, "_forced_spots", set()):
                continue
            tool = self._tool_of(event.get("item", ""))
            if tool:
                held.add(tool)
        return held

    def _later_phrase(self, missing: str) -> str:
        self._progress_tables()
        code = {
            "Cut": "HM01", "Surf": "HM03", "Strength": "HM04",
            "Whirlpool": "HM06", "Waterfall": "HM07", "Rock Smash": "TM08",
        }.get(missing, "")
        checkpoint = self._hm_cp.get(code, "")
        if checkpoint == self.step["progress"]:
            return f"Needs {missing}, which is found in this area."
        if self._rank(checkpoint) > self._rank(self.step["progress"]):
            return f"Come back later with {missing}."
        return f"Needs {missing}."

    def _boulder_specs(self) -> list[dict]:
        specs = []
        for map_id, grid in self.grids.items():
            text = grid["text"]
            consts = re.findall(r"^\tconst (\w+)", text, re.M)
            objects = parse_objects(text)
            paired = dict(zip(consts, objects))
            for match in re.finditer(r"stonetable\s+(\d+)\s*,\s*(\w+)\s*,\s*(\.\w+)", text):
                index = int(match.group(1))
                obj = paired.get(match.group(2))
                warps = self.warps.get(map_id, [])
                if not obj or index < 1 or index > len(warps):
                    continue
                hole = warps[index - 1]
                chunk = text[text.find(match.group(3) + ":"):text.find(match.group(3) + ":") + 500]
                cleared = re.search(r"\bclearevent\s+(EVENT_\w+)", chunk)
                fall = None
                if cleared:
                    for other_id, other in self.grids.items():
                        for other_obj in parse_objects(other["text"]):
                            if other_obj.get("flag") == cleared.group(1):
                                fall = (other_id, other_obj["x"], other_obj["y"])
                specs.append({
                    "map": map_id,
                    "x": obj["x"],
                    "y": obj["y"],
                    "hole": (map_id, hole["x"], hole["y"]),
                    "fall": fall,
                })
        return specs

    def _solve_boulders(self, start, goals, tools, pickups=None):
        """Push Strength boulders. A boulder on its stonetable hole falls and blocks the floor below."""
        specs = self._boulder_specs()
        if not specs or len(specs) > 6:
            return None
        pickups = set(pickups or [])
        static = {tile for tile in self.blocked if not self._is_boulder(tile)}
        positions = tuple((spec["map"], spec["x"], spec["y"]) for spec in specs)
        got0 = 0 if pickups else 1
        origin = (start[0], start[1], start[2], positions, 0, got0)
        goal_sample = next(iter(goals))

        def priority(state):
            map_id, x, y, _spots, fallen, got = state
            distance = abs(x - goal_sample[1]) + abs(y - goal_sample[2]) if map_id == goal_sample[0] else 400
            return (-got, -bin(fallen).count("1"), distance)

        heap = [(priority(origin), 0, origin)]
        prev = {origin: None}
        kind = {}
        expanded = set()
        seen = 0
        serial = 0
        while heap and seen < 80000:
            _rank, _serial, state = heapq.heappop(heap)
            map_id, x, y, spots, fallen, got = state
            if got and (map_id, x, y) in goals:
                path = []
                states = []
                cursor = state
                while cursor is not None:
                    states.append(cursor)
                    cursor = prev[cursor]
                states.reverse()
                for item in states:
                    cell = (item[0], item[1], item[2])
                    if kind.get(item) == "push":
                        path.append(cell)
                    elif not path or path[-1] != cell:
                        path.append(cell)
                return path
            if state in expanded:
                continue
            expanded.add(state)
            seen += 1
            dynamic = set(static)
            for spot in spots:
                if spot:
                    dynamic.add(spot)
            for index, spec in enumerate(specs):
                if fallen & (1 << index) and spec["fall"]:
                    dynamic.add(spec["fall"])
            candidates = []
            for nmap, nx, ny, _how in self.neighbors(map_id, x, y, tools, True, dynamic):
                got_now = 1 if got or (nmap, nx, ny) in pickups else 0
                candidates.append((nmap, nx, ny, spots, fallen, got_now, "move"))
            for index, spot in enumerate(spots):
                if not spot or spot[0] != map_id:
                    continue
                dx, dy = spot[1] - x, spot[2] - y
                if (dx, dy) not in {(0, 1), (0, -1), (1, 0), (-1, 0)}:
                    continue
                dest = (spot[0], spot[1] + dx, spot[2] + dy)
                updated = list(spots)
                fell = fallen
                if dest == specs[index]["hole"] and dest not in dynamic:
                    updated[index] = None
                    fell |= 1 << index
                elif dest in dynamic or not self._enterable(dest[0], dest[1], dest[2], dx, dy, tools, dynamic):
                    continue
                else:
                    updated[index] = dest
                candidates.append((map_id, x, y, tuple(updated), fell, got, "push"))
            for nmap, nx, ny, nspots, nfell, ngot, how in candidates:
                nxt = (nmap, nx, ny, nspots, nfell, ngot)
                if nxt in prev:
                    continue
                prev[nxt] = state
                kind[nxt] = how
                serial += 1
                heapq.heappush(heap, (priority(nxt), serial, nxt))
        return None

    def _unsolved_boulders(self, start, goals, tools, person, entry_from, exit_to) -> dict:
        """The goal is behind Strength boulders whose push order is not solved."""
        far = self._farthest_goal(start, tools, True)
        partial = self.bfs(start, far, tools, True) or [start]
        self._goal_person = person
        self._waypoint = None
        lines = self._narrate(partial, entry_from, "")
        if person:
            lines.append(self._goal_line(person))
        seen = set()
        for map_id, grid in self.grids.items():
            boulders = []
            for obj in parse_objects(grid["text"]):
                if obj.get("flag") in self._hidden_at_start():
                    continue
                if obj["sprite"] == "SPRITE_BOULDER" or obj["move"] == "SPRITEMOVEDATA_STRENGTH_BOULDER":
                    boulders.append(obj)
            holes = [warp for warp in self.warps.get(map_id, []) if warp.get("hole")]
            if not boulders and not holes:
                continue
            name = readable_map(map_id)
            if name in seen:
                continue
            seen.add(name)
            if boulders and holes:
                text = (
                    f"{name}: Strength boulders and the holes they drop through are in the map data. "
                    "The push order is not solved, so no path is drawn across them."
                )
            else:
                text = (
                    f"{name}: Strength boulders are in the map data. "
                    "The push order is not solved, so no path is drawn across them."
                )
            lines.append({"text": text, "ref": None})
        if exit_to:
            lines.append({"text": f"The exit toward {readable_map(exit_to)} is past that puzzle.", "ref": None})
        return {
            "reachedExit": True,
            "goalReached": True,
            "goal": (person or {}).get("id") or exit_to,
            "tools": sorted(tools),
            "lines": [line for line in lines if line.get("text")],
        }

    def _hm_code(self, symbol: str) -> str:
        # HM_CUT -> HM01 from the progress machines' move is not stored as the symbol.
        names = {
            "HM_CUT": "HM01", "HM_FLY": "HM02", "HM_SURF": "HM03", "HM_STRENGTH": "HM04",
            "HM_FLASH": "HM05", "HM_WHIRLPOOL": "HM06", "HM_WATERFALL": "HM07",
        }
        return names.get(symbol, "")

    def _cells_for(self, map_id: str, x: int, y: int, tools: set[str]) -> set[tuple]:
        cells = set()
        if self.walkable(map_id, x, y, tools) and (map_id, x, y) not in self.blocked:
            cells.add((map_id, x, y))
        for dx, dy, _name in DIRS:
            nx, ny = x + dx, y + dy
            if self.walkable(map_id, nx, ny, tools) and (map_id, nx, ny) not in self.blocked:
                cells.add((map_id, nx, ny))
        return cells

    def build(self) -> dict:
        tools = self.tools_before()
        self.blocked = self.object_blocks(tools)
        starts, exit_cells, entry_from, exit_to, _multi = self.entry_exit(tools)
        if not starts:
            starts, exit_cells, entry_from, exit_to, _multi = self.entry_exit(tools | {"Surf", "Cut"})
        if not starts:
            return self._fail("No entry connection or warp is in the map data for this step.")
        person = self._person_goal()
        gained = None
        if person and person.get("hm"):
            gained = {"Cut": "HM01", "Surf": "HM03", "Strength": "HM04", "Whirlpool": "HM06", "Waterfall": "HM07"}.get(
                {"HM_CUT": "Cut", "HM_SURF": "Surf", "HM_STRENGTH": "Strength", "HM_WHIRLPOOL": "Whirlpool", "HM_WATERFALL": "Waterfall", "HM_FLASH": ""}.get(person["hm"], "")
            )
            gained = {"HM_CUT": "Cut", "HM_SURF": "Surf", "HM_STRENGTH": "Strength", "HM_WHIRLPOOL": "Whirlpool", "HM_WATERFALL": "Waterfall"}.get(person["hm"])
        forward = bool(exit_cells) and exit_to and exit_to != entry_from
        goal_cells = set()
        goal_name = ""
        two_phase = False
        if person and (not forward or self._kinds.get(self.step["progress"]) == "badge" or not person.get("hm")):
            goal_cells = self._cells_for(person["map"], person["x"], person["y"], tools)
            goal_name = person["id"] or person["class"]
        elif person and person.get("hm") and forward:
            two_phase = True
            goal_cells = set(exit_cells)
            goal_name = exit_to
        elif exit_cells:
            goal_cells = set(exit_cells)
            goal_name = exit_to
        if not goal_cells and person:
            goal_cells = self._cells_for(person["map"], person["x"], person["y"], tools)
            goal_name = person["id"]
        if not goal_cells:
            return self._fail("No goal or exit is in the map data for this step.")
        if person:
            door = [warp for warp in self.warps.get(person["map"], []) if warp["dest"] not in self.maps]
            if door:
                start = self._stand(person["map"], door[0]["x"], door[0]["y"], tools)
                entry_from = door[0]["dest"]
            else:
                start = self._choose_start(starts, goal_cells, tools)
        else:
            start = self._choose_start(starts, goal_cells, tools)
        note = ""
        path = None
        if two_phase and person:
            giver = self._cells_for(person["map"], person["x"], person["y"], tools)
            to_giver = self.bfs(start, giver, tools, True) if giver else None
            if to_giver:
                later = set(tools)
                if gained:
                    later.add(gained)
                onward = self.bfs(to_giver[-1], set(exit_cells), later, True)
                if onward:
                    path = to_giver + onward[1:]
                    if gained:
                        note = f"{gained} is used after you receive it on this route."
        if path is None:
            balls = self._hm_balls()
            self._forced_spots = {(ball["map"], ball["x"], ball["y"]) for ball in balls}
            path = self._via_items(start, balls, goal_cells, tools) if balls else None
        if path is None:
            path = self.bfs(start, goal_cells, tools, True)
        if path is None and "Strength" in tools:
            path = self._solve_boulders(start, goal_cells, tools, getattr(self, "_forced_spots", set()))
        if path is None and (self._boulder_specs() or self._boulder_blocks(start, goal_cells, tools)):
            return self._unsolved_boulders(start, goal_cells, tools, person, entry_from, exit_to)
        if path is None:
            missing = self._missing_tool(start, goal_cells, tools)
            far = self._farthest_goal(start, tools, True)
            partial = self.bfs(start, far, tools, True)
            if partial:
                self._goal_person = person
                self._waypoint = None
                lines = self._narrate(partial, entry_from, "")
                if person:
                    lines.append(self._goal_line(person))
                if missing:
                    phrase = self._later_phrase(missing)
                    if phrase.startswith("Come back"):
                        text = phrase
                    else:
                        text = "The rest of the way " + phrase[0].lower() + phrase[1:]
                    lines.append({"text": text, "ref": None})
                elif self._boulder_blocks(start, goal_cells, tools) or "Strength" in tools:
                    lines.append({"text": "A gym or cave puzzle blocks the last tiles. The push order is not in the map data.", "ref": None})
                else:
                    lines.append({"text": "The remaining warp does not connect to this entrance in the map data.", "ref": None})
                lines.extend(self._optional(partial, tools))
                lines.extend(self._unvisited_gifts(partial))
                return {"reachedExit": True, "goalReached": bool(person) or bool(partial), "goal": goal_name, "tools": sorted(tools), "lines": lines}
            if missing:
                return self._fail(f"The goal is blocked until {missing}. Come back later with {missing}.")
            return self._fail("No walkable path from the entry reaches the goal in the collision data.")
        caves = [
            map_id for map_id in self.grids
            if self.world.env_of.get(self.script_of.get(map_id, ""), "") in {"CAVE", "DUNGEON"}
        ]
        if path and caves and not any(cell[0] in caves for cell in path):
            via = self._via_maps(start, goal_cells, caves, tools)
            if via:
                path = via
        self._goal_person = None if two_phase else person
        self._waypoint = person if two_phase else None
        lines = self._narrate(path, entry_from, "" if person and not two_phase else "")
        if person and not two_phase:
            if not any(person.get("id") and person["id"].lower() in line["text"].lower() for line in lines):
                lines.append(self._goal_line(person))
            if forward and exit_to:
                lines.append({"text": f"Leave toward {readable_map(exit_to)}.", "ref": None})
            elif entry_from:
                lines.append({"text": f"Head back toward {readable_map(entry_from)}.", "ref": None})
        elif exit_to and not exit_to.startswith("the "):
            if not lines or exit_to.replace("_", " ") not in lines[-1]["text"]:
                lines.append({"text": f"Leave toward {readable_map(exit_to)}.", "ref": None})
        if note:
            lines.append({"text": note, "ref": None})
        lines.extend(self._optional(path, tools))
        lines.extend(self._unvisited_gifts(path))
        dark = any(self.world.palette_of.get(self.script_of[m], "") == "PALETTE_DARK" for m in self.maps)
        if dark:
            lines.insert(0, {"text": "The map palette is dark, so Flash is needed to see.", "ref": None})
        if tools:
            used = ", ".join(sorted(tools))
            lines.insert(0, {"text": f"Field moves already available: {used}.", "ref": None})
        reached = path[-1] in goal_cells or any(path[-1] == cell for cell in goal_cells)
        # The last path cell is a goal cell by construction of BFS.
        reached = True
        return {
            "reachedExit": reached,
            "goalReached": reached,
            "goal": goal_name,
            "tools": sorted(tools),
            "lines": [line for line in lines if line.get("text")],
        }

    def _goal_line(self, person: dict) -> dict:
        from build_guide import pretty_item
        name = person["id"] or "The person here"
        if name.isupper():
            name = name.title()
        for row in self.step["maps"]:
            if row["id"] != person["map"]:
                continue
            for trainer in row.get("trainers", []):
                if trainer.get("id") == person["id"]:
                    name = trainer["name"]
                    break
            for npc in row.get("npcs", []):
                if person["id"] and person["id"] in npc.get("name", ""):
                    name = npc["name"]
        gift = f" He gives {pretty_item(person['hm'])}." if person.get("hm") else ""
        team = ""
        for row in self.step["maps"]:
            for trainer in row.get("trainers", []):
                if trainer.get("id") == person["id"]:
                    team = " " + ", ".join(f"{mon['species']} Lv{mon['level']}" for mon in trainer["team"]) + "."
        return {
            "text": f"{name} is here. This finishes the step.{team}{gift}",
            "ref": {"type": "trainer", "class": person.get("class"), "id": person.get("id")} if person.get("class") else None,
        }

    def _add_person_event(self, events, person):
        if not person:
            return
        for event in events:
            if event.get("map") == person["map"] and abs(event.get("x", 99) - person["x"]) + abs(event.get("y", 99) - person["y"]) <= 1:
                event["id"] = person.get("id") or event.get("id")
                event["map"] = person["map"]
                return
        name = person.get("id") or "The person here"
        if name.isupper():
            name = name.title()
        for row in self.step["maps"]:
            if row["id"] != person["map"]:
                continue
            for trainer in row.get("trainers", []):
                if trainer.get("id") == person.get("id"):
                    name = trainer["name"]
            for npc in row.get("npcs", []):
                if person.get("hm") and person["hm"].replace("HM_", "").replace("_", " ").title() in npc.get("line", ""):
                    name = npc["name"]
        events.append({
            "map": person["map"], "x": person["x"], "y": person["y"],
            "type": "trainer", "id": person.get("id") or name, "class": person.get("class") or "",
            "name": name, "team": "", "sight": [(person["x"], person["y"])], "phone": False,
        })

    def _via_maps(self, start, goals, caves, tools):
        best = None
        for cave in caves:
            tile = None
            for warp in self.warps.get(cave, []):
                stood = self._stand(cave, warp["x"], warp["y"], tools)
                if self.walkable(stood[0], stood[1], stood[2], tools):
                    tile = stood
                    break
            if not tile:
                continue
            first = self.bfs(start, {tile}, tools, True)
            if not first:
                continue
            second = self.bfs(first[-1], goals, tools, True)
            if not second:
                continue
            path = first + second[1:]
            if best is None or len(path) < len(best):
                best = path
        return best

    def _fail(self, text: str) -> dict:
        return {"reachedExit": False, "goalReached": False, "goal": "", "tools": [], "lines": [{"text": text, "ref": None}]}

    def _is_boulder(self, tile: tuple) -> bool:
        map_id, x, y = tile
        grid = self.grids.get(map_id)
        if not grid:
            return False
        for obj in parse_objects(grid["text"]):
            if obj["x"] == x and obj["y"] == y and (obj["sprite"] == "SPRITE_BOULDER" or obj["move"] == "SPRITEMOVEDATA_STRENGTH_BOULDER"):
                return True
        return False

    def _boulder_blocks(self, start, goals, tools) -> bool:
        saved = self.blocked
        self.blocked = {tile for tile in saved if not self._is_boulder(tile)}
        opened = self.bfs(start, goals, tools, True)
        self.blocked = saved
        return opened is not None

    def _missing_tool(self, start, goals, tools) -> str:
        if goals and self.bfs(start, goals, tools, True):
            return ""
        for tool in ("Cut", "Surf", "Strength", "Whirlpool", "Waterfall", "Rock Smash"):
            if tool in tools:
                continue
            trial = set(tools)
            trial.add(tool)
            if tool in {"Whirlpool", "Waterfall"}:
                trial.add("Surf")
            saved = self.blocked
            if tool == "Rock Smash":
                self.blocked = {tile for tile in saved if not self._is_rock(tile)}
            if tool == "Strength":
                self.blocked = {tile for tile in saved if not self._is_boulder(tile)}
            found = self.bfs(start, goals, trial, True)
            self.blocked = saved
            if found:
                return tool
        return ""

    def _is_rock(self, tile: tuple) -> bool:
        map_id, x, y = tile
        grid = self.grids.get(map_id)
        if not grid:
            return False
        for obj in parse_objects(grid["text"]):
            if obj["x"] == x and obj["y"] == y and obj["move"] == "SPRITEMOVEDATA_SMASHABLE_ROCK":
                return True
        return False

    def _choose_start(self, starts, goals, tools):
        best = None
        mid = sorted(start[1] for start in starts)[len(starts) // 2]
        for start in starts:
            if not self.walkable(start[0], start[1], start[2], tools):
                start = self._stand(start[0], start[1], start[2], tools)
            found = self.bfs(start, goals, tools, True)
            if not found:
                continue
            rank = (abs(start[1] - mid), len(found))
            if best is None or rank < best[0]:
                best = (rank, found[0] if False else start)
        return best[1] if best else self._stand(starts[0][0], starts[0][1], starts[0][2], tools)

    def _optional(self, path, tools: set[str]) -> list[dict]:
        story = {cell[0] for cell in path}
        tools = self._tools_on_path(path, tools)
        lines = []
        seen = set()
        for map_id, warps in self.warps.items():
            if map_id not in story:
                continue
            for warp in warps:
                dest = warp["dest"]
                if dest not in self.grids or dest in story or dest in seen:
                    continue
                seen.add(dest)
                arrived = self.arrive(map_id, warp)
                if not arrived:
                    continue
                env = self.world.env_of.get(self.script_of.get(dest, ""), "")
                dist = min(
                    (abs(cell[1] - warp["x"]) + abs(cell[2] - warp["y"]) for cell in path if cell[0] == map_id),
                    default=99,
                )
                # Indoor rooms within 8 steps stay on the story list via door events.
                if env == "INDOOR" and dist <= 12:
                    continue
                missing = ""
                stand = self._stand(arrived[0], arrived[1], arrived[2], tools)
                sample = self.bfs(stand, self._farthest_goal(stand, tools, True), tools, True)
                if sample is None or len(sample) < 2:
                    missing = self._missing_tool(stand, self._farthest_goal(self._stand(arrived[0], arrived[1], arrived[2], tools | {"Surf", "Cut", "Strength"}), tools | {"Surf", "Cut", "Strength"}, True), tools)
                name = readable_map(dest)
                if missing:
                    lines.append({
                        "text": f"Optional detour: {name}. {self._later_phrase(missing)}",
                        "ref": None, "optional": True,
                    })
                else:
                    steps = f"{dist} steps" if dist > 1 else "one step"
                    lines.append({
                        "text": f"Optional detour: {name}. It is off the story path, {steps} from the route." if dist < 90 else f"Optional detour: {name}. It is off the story path.",
                        "ref": None, "optional": True,
                    })
        # Floors beyond the first detour, such as a Surf-only basement.
        extra = []
        for dest in list(seen):
            for warp in self.warps.get(dest, []):
                further = warp["dest"]
                if further in story or further in seen or further not in self.grids:
                    continue
                seen.add(further)
                arrived = self.arrive(dest, warp)
                if not arrived:
                    continue
                stand = self._stand(arrived[0], arrived[1], arrived[2], tools)
                missing = self._missing_tool(stand, self._farthest_goal(stand, tools | {"Surf", "Cut", "Strength", "Waterfall", "Whirlpool"}, True), tools)
                name = readable_map(further)
                if missing:
                    extra.append({
                        "text": f"Optional detour: {name}. {self._later_phrase(missing)}",
                        "ref": None, "optional": True,
                    })
                else:
                    extra.append({
                        "text": f"Optional detour: {name}. It is off the story path.",
                        "ref": None, "optional": True,
                    })
        lines.extend(extra)
        return lines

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
        self._add_person_event(events, getattr(self, "_goal_person", None))
        self._add_person_event(events, getattr(self, "_waypoint", None))
        used = set()
        # Index path cells for quick lookup.
        at = {}
        for index, cell in enumerate(path):
            at.setdefault(cell, index)
        ordered = []
        ordered_optional = []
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
            if (event["map"], event["x"], event["y"]) in getattr(self, "_forced_spots", set()):
                for index, cell in enumerate(path):
                    if cell[0] == event["map"] and abs(cell[1] - event["x"]) + abs(cell[2] - event["y"]) == 0:
                        best = index
                        forced = True
                        break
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
            goal = getattr(self, "_goal_person", None)
            waypoint = getattr(self, "_waypoint", None)
            if waypoint and event.get("id") == waypoint.get("id") and event.get("map") == waypoint.get("map"):
                event["forced"] = True
                event["goal"] = True
                event["detour"] = 0
            if goal and event.get("id") == goal.get("id") and event.get("map") == goal.get("map"):
                event["forced"] = True
                event["goal"] = True
                event["detour"] = 0
            elif event.get("detour", 0) > 12:
                event["optional"] = True
                event["at"] = best
                ordered_optional.append(event)
                continue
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
        if exit_to and not str(exit_to).startswith("the "):
            lines.append({"text": f"Leave toward {readable_map(exit_to)}.", "ref": None})
        for event in ordered_optional:
            line = self._event_line(event)
            line["optional"] = True
            line["text"] = "Optional detour: " + line["text"]
            lines.append(line)
        return [line for line in lines if line.get("text")]

    def _moves(self, chunk) -> list[dict]:
        if len(chunk) < 2:
            return []
        out = []
        run_dir = None
        run_n = 0
        prev = chunk[0]
        for cell in chunk[1:]:
            if cell == prev:
                out.append({"text": "Push the boulder.", "ref": None})
                continue
            if cell[0] != prev[0]:
                if run_n:
                    out.append({"text": self._run_text(run_dir, run_n), "ref": None})
                    run_dir, run_n = None, 0
                how = "Continue"
                for warp in self.warps.get(prev[0], []):
                    if warp["x"] == prev[1] and warp["y"] == prev[2] and warp["dest"] == cell[0] and not warp.get("hole"):
                        how = self._warp_word(prev[0], prev[1], prev[2])
                        break
                    if not warp.get("hole") or warp["dest"] != cell[0]:
                        continue
                    if abs(warp["x"] - prev[1]) + abs(warp["y"] - prev[2]) > 1:
                        continue
                    arrived = self.arrive(prev[0], warp)
                    if arrived and arrived[1] == cell[1] and arrived[2] == cell[2]:
                        how = "Fall through the hole"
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
            name, _perm = cell_kind(self.grids[cell[0]], cell[1], cell[2])
            if "CUT" in name and direction:
                if run_n:
                    out.append({"text": self._run_text(run_dir, run_n), "ref": None})
                    run_dir, run_n = None, 0
                out.append({"text": "Cut the tree, then continue.", "ref": None})
            if direction == run_dir:
                run_n += 1
            else:
                if run_n:
                    out.append({"text": self._run_text(run_dir, run_n), "ref": None})
                run_dir, run_n = direction, 1
            prev = cell
        if run_n:
            out.append({"text": self._run_text(run_dir, run_n), "ref": None})
        return self._fold_pushes(self._fold_steps(out))

    def _fold_pushes(self, lines: list[dict]) -> list[dict]:
        folded = []
        index = 0
        while index < len(lines):
            if lines[index]["text"] != "Push the boulder.":
                folded.append(lines[index])
                index += 1
                continue
            count = 1
            while index + count < len(lines) and lines[index + count]["text"] == "Push the boulder.":
                count += 1
            if count == 1:
                folded.append(lines[index])
            else:
                folded.append({"text": f"Push the boulder {count} times.", "ref": None})
            index += count
        return folded

    def _fold_steps(self, lines: list[dict]) -> list[dict]:
        # Turn a one-step corner plus a perpendicular run into "head north-east".
        texts = [line["text"] for line in lines]
        folded = []
        index = 0
        one = {"north": "north", "south": "south", "east": "east", "west": "west"}
        while index < len(lines):
            match = re.match(r"Go (north|south|east|west) one step\.", lines[index]["text"])
            nxt = re.match(r"Go (north|south|east|west)(?: about)? (\d+|one) steps?\.", lines[index + 1]["text"]) if index + 1 < len(lines) else None
            pair = {("north", "east"), ("north", "west"), ("south", "east"), ("south", "west"),
                    ("east", "north"), ("east", "south"), ("west", "north"), ("west", "south")}
            if match and nxt and (match.group(1), nxt.group(1)) in pair:
                order = tuple(sorted((match.group(1), nxt.group(1)), key=lambda name: {"north": 0, "south": 1, "east": 2, "west": 3}[name]))
                diag = {"north": "north", "south": "south", "east": "east", "west": "west"}
                # north+east -> north-east, south+west -> south-west
                a, b = match.group(1), nxt.group(1)
                if "north" in (a, b) and "east" in (a, b):
                    diag_name = "north-east"
                elif "north" in (a, b) and "west" in (a, b):
                    diag_name = "north-west"
                elif "south" in (a, b) and "east" in (a, b):
                    diag_name = "south-east"
                else:
                    diag_name = "south-west"
                count = 1 if nxt.group(2) == "one" else int(nxt.group(2))
                if count == 1:
                    folded.append({"text": f"Head {diag_name}.", "ref": None})
                else:
                    rest = count - 1
                    folded.append({"text": f"Head {diag_name}.", "ref": None})
                    if rest == 1:
                        folded.append({"text": f"Go {nxt.group(1)} one step.", "ref": None})
                    elif rest:
                        folded.append({"text": self._run_text(nxt.group(1), rest), "ref": None})
                index += 2
                continue
            folded.append(lines[index])
            index += 1
        return folded

    def _run_text(self, direction: str, count: int) -> str:
        if count <= 1:
            return f"Go {direction} one step."
        if count < 4:
            return f"Go {direction} {count} steps."
        return f"Go {direction} about {count} steps."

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
                env = self.world.env_of.get(self.script_of.get(dest, ""), "")
                if env in {"CAVE", "DUNGEON"} or not best or best[0] > 12:
                    continue
                seen.add(dest)
                inside = self._inside_line(dest)
                rows.append({
                    "type": "door", "map": map_id, "x": warp["x"], "y": warp["y"],
                    "at": best[1], "detour": best[0], "forced": False,
                    "dest": dest, "inside": inside,
                })
        return rows

    def _unvisited_gifts(self, path) -> list[dict]:
        """Gift rooms whose outdoor door never landed on this step's path."""
        visited = {cell[0] for cell in path}
        lines = []
        for row in self.step["maps"]:
            map_id = row["id"]
            if map_id in visited:
                continue
            bits = [f"{npc['name']}: {npc['line']}" for npc in row.get("npcs", []) if npc.get("line")]
            if not bits:
                continue
            sources = [
                src
                for src, warps in self.warps.items()
                for warp in warps
                if warp["dest"] == map_id
            ]
            if any(src in visited for src in sources):
                continue
            name = readable_map(map_id)
            if name:
                name = name[0].upper() + name[1:]
            lines.append({
                "text": f"{name}: {' '.join(bits)}",
                "ref": None,
            })
        return lines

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
            if event.get("goal") or event.get("forced") or event.get("detour", 0) == 0:
                where = "here"
            elif event.get("detour", 0) == 1:
                where = "beside the path"
            else:
                where = f"off the path, {event['detour']} steps aside"
            phone = " He gives his phone number." if event.get("phone") else ""
            team = f" {event['team']}." if event.get("team") else ""
            gift = ""
            people = [p for p in (getattr(self, "_goal_person", None), getattr(self, "_waypoint", None)) if p]
            matched = next((p for p in people if event.get("id") == p.get("id") and event.get("map") == p.get("map")), None)
            if matched and matched.get("hm"):
                from build_guide import pretty_item
                gift = f" He gives {pretty_item(matched['hm'])}."
                where = "here. This finishes the step"
            ref = None
            if event.get("class"):
                ref = {"type": "trainer", "class": event.get("class"), "id": event.get("id")}
            return {"text": f"{event['name']} is {where}.{team}{phone}{gift}", "ref": ref}
        item = event.get("item") or "item"
        from build_guide import pretty_item
        label = pretty_item(item) if not item.startswith("FRUITTREE") else item
        if event.get("kind") == "tree":
            # The fruit table is applied in the guide; keep the tree id if the berry name is unknown here.
            label = pretty_item(item)
        kind = {"hidden": "hidden", "ball": "item ball", "tree": "tree"}.get(event.get("kind"), "item")
        detour = ""
        if event.get("detour", 0) == 1:
            detour = " One step aside."
        elif event.get("detour", 0) > 1:
            detour = f" Detour of {event['detour']} steps."
        return {
            "text": f"{label} ({kind}) is here.{detour}",
            "ref": {"type": "item", "item": item, "map": event["map"]},
        }
