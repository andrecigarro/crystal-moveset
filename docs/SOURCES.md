# Data sources, licenses, and Crystal-specific notes

## Recommended bundle source

**PokéAPI CSV dump** is the primary source for this project.

- Repo: https://github.com/PokeAPI/pokeapi
- CSVs: https://github.com/PokeAPI/pokeapi/tree/master/data/v2/csv
- Live API (same data model): https://pokeapi.co/docs/v2
- License: BSD-3-Clause — https://github.com/PokeAPI/pokeapi/blob/master/LICENSE.md
- Snapshot used by `scripts/build_crystal.py`: commit `5787c890a4d0650e4c624bf1d17e5e7286b4500c` (2026-12-03)
- Offline bundling: permitted, provided the copyright notice and license text are retained. Pokémon names are trademarks of Nintendo and Game Freak (the PokéAPI license names Nintendo). This project is an unofficial fan tool.

### How Crystal learnsets appear

- Version group `crystal` is id **4**: https://pokeapi.co/api/v2/version-group/crystal/
- Learn methods present on that version group: `level-up`, `egg`, `tutor`, `machine`.
- Table `pokemon_moves.csv`, rows with `version_group_id=4`:
  - method `1` = level-up (`level` is the learn level)
  - method `2` = egg
  - method `3` = tutor
  - method `4` = machine (join `machines.csv` on `move_id` + `version_group_id=4` to get TM/HM item codes)
- Crystal tutors in this snapshot: **exactly three moves**, ids 53 / 85 / 58 (Flamethrower, Thunderbolt, Ice Beam), 220 Pokémon-move rows, 153 species. This matches the in-game tutor list.

### How historically correct Gen II stats are produced

Current `moves.csv` values are *latest generation*. Do not use them raw for Crystal.

1. **CSV path (used by the build script):** `move_changelog.csv`. Each row is the *old* power / accuracy / PP / type / effect that applied *before* `changed_in_version_group_id`. Start from current stats, then apply every changelog whose version-group `order` is **greater than** Crystal’s order (6), newest first.
   - Example: Ice Beam current power is 90; changelog row for version group `x-y` (id 15) has power 95, so Crystal is 95.
   - Example: Tackle current is 40/100; rolled back through later changes to **35 power, 95 accuracy** in Gen II.
2. **API path (equivalent):** `GET /api/v2/move/{id}/` → `past_values[]`. Each entry’s `version_group` is when the change happened; the fields are the pre-change values. Ice Beam: `past_values[0].power = 95`, `version_group = x-y`.
3. **Flavor text:** `move_flavor_text.csv`, `version_group_id=4`, English (`language_id=9`) — 251 Crystal in-game descriptions.
4. **Mechanical effect text:** `move_effect_prose.csv` for the historical `effect_id` (after changelog rollback). If `move_effect_changelog.csv` records a later wording change, the old prose is preferred.
5. **Category (Gen II–III):** not the modern per-move `damage_class`. Physical vs special is taken from the move’s **type** (`types.csv` `damage_class_id`). Status moves stay status.
6. **Hidden Power:** current games use power 60. In Gen II the power (and type) depend on DVs. The build script stores `power: null` and `variablePower: true` rather than publishing 60 or a placeholder 1 from the changelog.

### Typings (no Magnemite override)

`pokemon_types_past.generation_id` is the last generation in which the listed typing applied. The build keeps a past row when that generation is still at or after Gen II.

- Magnemite and Magneton are Electric-only in that table only for generation I. Their current types are Electric/Steel, which is the Crystal typing: Steel was introduced in Gen II and both species gained it then. An earlier override forced them back to Electric-only on the incorrect claim that Steel was added in Gen IV. That override is gone. The build fails if either species is not Electric/Steel.
- Fairy was added in Gen VI. Past rows with `generation_id` 5 (Clefairy, Jigglypuff, Togepi, Marill, Snubbull, Mr. Mime, and their relatives) still apply, so those species are not Fairy in the Crystal data.
- Gen II Steel Pokémon (Forretress, Steelix, Scizor, Skarmory) keep Steel. Nothing in the build removes it.

Citations: [Magnemite](https://bulbapedia.bulbagarden.net/wiki/Magnemite_(Pok%C3%A9mon)), [Magneton](https://bulbapedia.bulbagarden.net/wiki/Magneton_(Pok%C3%A9mon)).

## Level-up moves, evolution, and the Move Deleter

Checked against pret/pokecrystal commit `96e5274b540c3b7f82be6622c18b6c419ea81f72`:

- [engine/pokemon/evolve.asm](https://github.com/pret/pokecrystal/blob/96e5274b540c3b7f82be6622c18b6c419ea81f72/engine/pokemon/evolve.asm) `FillMoves` builds a wild or gifted moveset from level-up moves at or below the current level. A new move fills an empty slot; when all four are full, the oldest is shifted out and the new move goes last. The same move is not added twice.
- [engine/battle/core.asm](https://github.com/pret/pokecrystal/blob/96e5274b540c3b7f82be6622c18b6c419ea81f72/engine/battle/core.asm) raises the level one step at a time and calls `LearnLevelMoves` at each step, on the species it is now, before the battle ends. `LearnLevelMoves` prompts only for moves whose level equals that step.
- `EvolveAfterBattle` runs from `ExitBattle`, after those prompts. You can cancel it (B) and an Everstone blocks it. On success, `LearnLevelMoves` runs again for the new species and only offers a move if that species learns it at the exact current level and the Pokémon does not already know it. Earlier moves of the new form are not backfilled. A pre-evolution move at a lower level than the evolved form's copy is delayed if you evolve first; a move the evolved form never learns is skipped.
- [engine/pokemon/learn.asm](https://github.com/pret/pokecrystal/blob/96e5274b540c3b7f82be6622c18b6c419ea81f72/engine/pokemon/learn.asm) refuses to forget an HM in the learn prompt. [maps/MoveDeletersHouse.asm](https://github.com/pret/pokecrystal/blob/96e5274b540c3b7f82be6622c18b6c419ea81f72/maps/MoveDeletersHouse.asm) is the deleter in Blackthorn City, with no fee in the script. There is no Move Reminder in this disassembly. The Move Reminder was introduced in FireRed and LeafGreen.

`app/data/evolutions.json` is extracted from [data/pokemon/evos_attacks.asm](https://github.com/pret/pokecrystal/blob/96e5274b540c3b7f82be6622c18b6c419ea81f72/data/pokemon/evos_attacks.asm) by `scripts/build_evolutions.py`. Species ids are that file's constants, which are National Dex numbers. Cyndaquil evolves at 14 and Quilava at 36, matching the asm. Level-up learnsets in `crystal.json` were already checked against the same file (Cyndaquil's Ember at 12 and Flame Wheel at 27; Quilava's Quick Attack at 21 and Flame Wheel at 31).

## TM, HM, and tutor availability

`app/data/progress.json` lists every Crystal TM and HM. Locations were checked against:

- [Bulbapedia's Generation II TM/HM list](https://bulbapedia.bulbagarden.net/wiki/List_of_TM_and_HM_locations_in_Generation_II)
- [Serebii's Crystal TM/HM page](https://www.serebii.net/crystal/tmhm.shtml)
- pret/pokecrystal commit `96e5274b` map scripts and [marts.asm](https://github.com/pret/pokecrystal/blob/96e5274b540c3b7f82be6622c18b6c419ea81f72/data/items/marts.asm)

A sample that agrees in all three: Flash is Sprout Tower, Swift is Union Cave B1F, Mud-Slap is Falkner's prize, Attract is Whitney's prize, Surf is the Dance Theatre, Thief is Team Rocket HQ B2F. Goldenrod Dept. Store 5F always sells the three punch TMs. Headbutt and Rock Smash join that mart only after their field gifts (`EVENT_GOT_TM02_HEADBUTT`, `EVENT_GOT_TM08_ROCK_SMASH`). Return and Frustration share one Sunday flag, so the player gets one of them, once. TM09 Psych Up is not a Crystal pickup. The move tutor is Bill's father after the Hall of Fame, cited on the Bulbapedia Move Tutor page and Serebii.

## Walkthrough

`app/data/guide.json` is built by `scripts/build_guide.py` from pret/pokecrystal commit `POKECRYSTAL_COMMIT` in `scripts/build_crystal.py` (`96e5274b`). Map scripts supply item balls, hidden items, gifts, NPCs, and trainers. `parties.asm` supplies levels. `marts.asm` supplies shops. `data/wild` supplies grass by morning, day, and night, and surf encounters. The step order and the "next" sentences are the only hand-written part (`scripts/guide_steps.json`). The numbered walk inside each step is a path through the map's collision grid, warps, and connections (`scripts/map_walk.py`). Ice keeps the entry direction until a normal tile or an obstacle, ledges hop two tiles, and a Strength boulder on its hole warp falls through and blocks the paired tile below. An HM found in the same step is not treated as already owned until the walk reaches that item. Nothing is copied from a published walkthrough.

## Other sources evaluated (not bundled)

### Pokémon Showdown

- https://github.com/smogon/pokemon-showdown
- Learnsets: `data/learnsets.ts`. Gen II tutor flag is `2T` (Crystal). Level-up `2Lxx`, TM/HM `2M`, egg `2E`.
- Gen II move *behavior* overrides: `data/mods/gen2/moves.ts` (inherits modern `data/moves.ts`; many power changes live in the main file’s generation logic, not only this mod).
- License: MIT — https://github.com/smogon/pokemon-showdown/blob/master/LICENSE
- Offline bundling: yes, keep the copyright notice. Useful as a cross-check or future legality layer. Not used as the PoC data source because Crystal-vs-Gold/Silver is easier to isolate in PokéAPI’s version group `crystal`, and because Showdown learnsets also encode inherited / transfer / event legality that a playthrough companion does not need by default.

### Bulbapedia

- License: CC BY-NC-SA (non-commercial, share-alike, attribution): https://bulbapedia.bulbagarden.net/wiki/Bulbapedia:Copyrights
- Used as a **citation and verification** source, not as a bundled database (NC/SA is a poor fit for a redistributable data file).
- Crystal tutor: https://bulbapedia.bulbagarden.net/wiki/Move_Tutor
- TM/HM locations: https://bulbapedia.bulbagarden.net/wiki/List_of_TM_and_HM_locations_in_Generation_II
- Verification pages:
  - https://bulbapedia.bulbagarden.net/wiki/Typhlosion_(Pok%C3%A9mon)/Generation_II_learnset
  - https://bulbapedia.bulbagarden.net/wiki/Gengar_(Pok%C3%A9mon)/Generation_II_learnset

### Serebii

- Crystal tutor: https://www.serebii.net/crystal/movetutor.shtml
- TM/HM list: https://www.serebii.net/crystal/tmhm.shtml
- Typhlosion G/S/C dex: https://serebii.net/pokedex-gs/157.shtml
- No public open license for scraping or redistributing the site. Used for verification and location/cost citations only.

### PokéDB (pokemondb.net)

- About / reuse policy: https://pokemondb.net/about — written content, design, and data layouts are not offered for reuse; there is no official downloadable API. They point people at Veekun / PokéAPI instead.
- Not used for bundling.

## Crystal move tutor (verified)

Bill’s father appears **outside the Goldenrod Game Corner** on **Wednesday and Saturday** after the player has entered the **Hall of Fame**, if they have the **Coin Case**. He teaches one of **Flamethrower, Thunderbolt, Ice Beam** for **4000 coins**, **one move per visit**.

- Bulbapedia (NPC identified as Bill’s father; Hall of Fame + Coin Case; 4000 coins): https://bulbapedia.bulbagarden.net/wiki/Move_Tutor
- Serebii (Goldenrod Game Corner, Wed/Sat, after the Champion, 4000 coins, one move per encounter): https://www.serebii.net/crystal/movetutor.shtml

## Crystal TMs and HMs: buyable vs one-time

In Generation II, **TMs are consumed** when used; **HMs are reusable**. Additional TM copies exist only if a shop or Game Corner sells them (or a later gift is repeated). Sources agree on the following **repeatable purchases**:

**Goldenrod Department Store 5F** (https://bulbapedia.bulbagarden.net/wiki/Walkthrough:Pok%C3%A9mon_Crystal/Part_6, https://www.smogon.com/ingame/guides/gsc_tm_locations):

- TM02 Headbutt — 2000 Poké Dollars, after the Ilex Forest gift
- TM08 Rock Smash — 1000 Poké Dollars, after the Route 36 gift
- TM33 Ice Punch — 3000
- TM41 ThunderPunch — 3000
- TM48 Fire Punch — 3000

**Goldenrod Game Corner:** TM14 Blizzard, TM25 Thunder, TM38 Fire Blast — 5500 coins each
(https://bulbapedia.bulbagarden.net/wiki/List_of_TM_and_HM_locations_in_Generation_II, https://www.serebii.net/crystal/tmhm.shtml).

**Celadon Department Store:** TM10 Hidden Power (3000), TM11 Sunny Day (2000), TM17 Protect (3000), TM18 Rain Dance (2000), TM37 Sandstorm (2000)
(https://www.smogon.com/ingame/guides/gsc_tm_locations, Bulbapedia TM list).

**Celadon Game Corner:** TM15 Hyper Beam (7500 coins), TM29 Psychic (3500 coins), TM32 Double Team (1500 coins).

All seven HMs are received once and are reusable (Ilex Forest, Cianwood, Ecruteak Kimono Girls, Olivine, Sprout Tower, Team Rocket HQ, Ice Path) — same two location pages as above.

Other TMs (gym gifts, overworld items, Sunday friendship TMs at Goldenrod 5F, etc.) are treated as **one-time** in the bundled metadata. TM21 Frustration and TM27 Return are Sunday gifts, not shop stock.
