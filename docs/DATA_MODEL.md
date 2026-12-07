# Data model

The app is keyed by **version group** (`crystal` today). Future games add another generated JSON with the same shape and a different `versionGroup`.

## Bundled game data (`app/data/crystal.json`)

```ts
type GameData = {
  versionGroup: string;       // "crystal"
  generation: number;         // 2
  gameName: string;
  meta: { sources: object; notes: string[] };
  tutor: TutorInfo;           // Crystal-only location / cost / days
  types: { id: number; key: string; name: string; category: "physical" | "special" | "status" | null }[];
  typeChart: Record<string, Record<string, number>>; // 100 = neutral, 200 = SE, 50 = NVE, 0 = immune
  machines: Record<string, Machine>;
  moves: Record<string, Move>; // keyed by PokéAPI move id
  species: Species[];
};

type Move = {
  id: number;
  key: string;                // "flamethrower"
  name: string;
  type: string;               // "fire"
  typeName: string;
  power: number | null;
  accuracy: number | null;    // null = no accuracy check / never misses
  pp: number | null;
  category: "physical" | "special" | "status";
  priority: number;
  effectChance: number | null;
  variablePower?: true;       // Hidden Power in Gen II
  shortEffect: string | null; // mechanical text
  effect: string | null;
  flavor: string | null;      // Crystal in-game English flavor text
};

type Species = {
  id: number;                 // National dex / species id
  key: string;
  name: string;
  types: string[];
  baseStats: { hp: number; atk: number; def: number; spa: number; spd: number; spe: number };
  learnset: {
    levelUp: { move: number; level: number }[];
    machine: { move: number; machine: string; kind: "TM" | "HM" }[];
    tutor: { move: number }[];
    egg: { move: number }[];
  };
};

type Machine = {
  code: string;               // "TM38"
  kind: "TM" | "HM";
  number: number;
  move: number;
  availability: "buyable" | "one-time" | "reusable-hm";
  where: string | null;
  cost: string | null;
};
```

## User party (local only)

Stored in **localStorage** key `crystal-moveset-party-v1` (IndexedDB is the natural upgrade if parties, notes, or multiple games grow). Never sent to a server.

```ts
type PartyEntry = {
  id: string;                 // uuid
  speciesId: number;
  nickname: string;
  level: number;              // 1–100
  game: string;               // version group id, "crystal"
  selectedMoves: number[];    // up to four move ids
  createdAt: string;          // ISO 8601
};
```
