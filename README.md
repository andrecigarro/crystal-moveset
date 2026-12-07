# Crystal Movesets

Offline Pokémon moveset companion, built first for **Pokémon Crystal** and for the **AYN Thor** small secondary screen. Static PWA: add a Pokémon, set its level, see every Crystal level-up / TM / HM / tutor move with Gen II stats, and get a playthrough recommendation you can override by hand.

Pokémon, Pokémon Crystal, and the creature names are trademarks of Nintendo and Game Freak. This is an unofficial fan tool. It is not affiliated with or endorsed by Nintendo, Game Freak, or The Pokémon Company.

Published site (GitHub Pages, project subpath): <https://andrecigarro.github.io/crystal-moveset/>

Asset URLs in `app/` are relative (`./…`), so the same files work at that subpath and when you serve `app/` itself as the site root. The service worker is registered with `scope: "./"`, and its cache list is resolved from `sw.js`, not from the domain root.

## Run locally

```bash
cd app
python3 -m http.server 8080
```

Open http://127.0.0.1:8080/ — the app fetches `data/crystal.json`. A service worker caches the shell and data for offline use after the first load (requires localhost or HTTPS).

To mimic the Pages subpath, serve a parent directory that contains this folder as `crystal-moveset/` and open `/crystal-moveset/`.

## Rebuild the data

`data/raw/` holds the PokéAPI CSV dump and is **not** in git (see `.gitignore`). Generated JSON is committed at `data/generated/crystal.json` and copied to `app/data/crystal.json`. Details and the pinned snapshot are in `docs/SOURCES.md`. The build script expects the CSVs from PokéAPI commit `5787c890a4d0650e4c624bf1d17e5e7286b4500c` (2026-12-03). That commit’s full `data/v2/csv` tree is about 65MB; the tables the script reads are about 22MB of it.

From the repo root, re-download that snapshot’s `data/v2/csv` tree and rebuild:

```bash
COMMIT=5787c890a4d0650e4c624bf1d17e5e7286b4500c
rm -rf /tmp/pokeapi-csv
git clone --filter=blob:none --sparse --no-checkout https://github.com/PokeAPI/pokeapi.git /tmp/pokeapi-csv
git -C /tmp/pokeapi-csv sparse-checkout set data/v2/csv
git -C /tmp/pokeapi-csv checkout "$COMMIT"
mkdir -p data/raw
cp /tmp/pokeapi-csv/data/v2/csv/*.csv data/raw/
rm -rf /tmp/pokeapi-csv

python3 scripts/build_crystal.py
```

`scripts/build_crystal.py` reads `data/raw/*.csv`, writes `data/generated/crystal.json`, `data/generated/crystal.pretty.json`, and `data/generated/verification.json`, and copies the compact JSON to `app/data/crystal.json`. It exits non-zero if the Crystal sanity checks fail. Keep `docs/POKEAPI-LICENSE.md` with any redistribution of that data (BSD-3-Clause).

## GitHub Pages

`.github/workflows/pages.yml` deploys the `app/` directory with `actions/configure-pages`, `actions/upload-pages-artifact`, and `actions/deploy-pages` on every push to `main` and via `workflow_dispatch`.

The workflow does not pass `enablement: true`. That option can create the Pages site only with a personal access token or GitHub App token, not with the default `GITHUB_TOKEN`, and setting it fails the job. Before the first deploy, set **Settings → Pages → Build and deployment → Source: GitHub Actions**.

## Thor screen (verified)

AYN Thor secondary (bottom) display, from the official user manual (Version 1.0, October 2025) and matching reviews:

- **3.92" AMOLED**, **1240 × 1080**, **31:27**, **60 Hz**, 550 nits
- Primary screen is 6.0" 1920 × 1080 120 Hz AMOLED
- Sources: [AYN Thor user manual](https://ae-pic-a1.aliexpress-media.com/kf/S213f6154dcca457eb0987270be4f1999S.pdf), [Notebookcheck](https://www.notebookcheck.net/AYN-Thor-dual-screen-handheld-begins-shipping-but-only-the-Snapdragon-8-Gen-2-version.1138344.0.html), [IGN review](https://sea.ign.com/ayn-thor/237841/review/ayn-thor-review)
- The manual’s 335 PPI figure for the bottom screen is inconsistent with 1240×1080 at 3.92" (that diagonal is about **419 PPI**). Some reviews write the resolution as 1080 × 1240; the 31:27 aspect matches 1240:1080.

The UI is a nearly-square, large-tap-target layout meant to run on that bottom (or side) screen while an emulator occupies the top screen.

## License

App code in this folder is for Andre Matos’s personal use. Bundled numerical data comes from PokéAPI (BSD-3-Clause); retain `docs/SOURCES.md` and `docs/POKEAPI-LICENSE.md` if you redistribute the JSON. Pokémon names are trademarks of Nintendo and Game Freak, and this is an unofficial fan tool. Official sprites are not bundled.
