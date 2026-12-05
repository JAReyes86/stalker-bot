# StalkerWeb

Vanilla HTML, CSS and ES modules; no runtime dependencies, account, backend, or framework. The roadmap is background reference; bot scheduling, character registration and inventories are outside this web v1.

## Local preview

From the repository root:

```powershell
python -m http.server 8000 --bind 127.0.0.1
```

Open http://localhost:8000/docs/. Opening `docs/index.html` via `file://` uses the generated classic-script app and the full bundled loot tables without local fetches; the roster uses sample names in that mode. The standard Python server's directory listing lets the app discover existing `../data/*.json` without requesting missing optional files. The roster loads imported names from `docs/data/` through its manifest; loot loads `docs/data/loot_tables.json` directly and falls back to a bundled copy if unavailable or invalid. Run `python scripts/build_pda_data.py` to rebuild names, then reload. Zone time is real time in `Europe/Kyiv`, independent of the bot's campaign clock. The battery and signal indicators are decorative.

## Item icons

Place `Maid's Vanilla HD Icons` and `Data's New Junk HD Icons` under `STALKER RP FILES`. From the repository root, run the extractor with the same Python interpreter that has Pillow installed.

```powershell
python -m pip install Pillow
python scripts/extract_item_icons.py
```

In this checkout Pillow is available through `.venv/Scripts/python.exe`. If your Python version has no compatible Pillow build, use a supported Python version in a virtual environment. The script exits with a setup message and preserves existing output if Pillow or either pack is missing. Pass `--packs-dir` to point to a different parent folder.

The extractor reads DDS, PNG, WebP and TGA textures, LTX grids with inheritance, and XML grid definitions and English item labels. It defaults to 50 px inventory cells and honors explicit cell dimensions. It prefers Maid's main layout and uses Data's icons first for Junk, with Maid first for the other categories. Matching uses normalized item IDs, display names, and reviewed aliases in `scripts/item_icon_aliases.json`. It prints ambiguous or unmatched items for manual review, writes the selected PNG crops under `docs/assets/items/generated/`, and refreshes `docs/data/item_icons.json` and the offline app.

Put durable manual assignments in `docs/data/item_icon_overrides.json`. The keys are loot item IDs. Values may be a pack section such as `"data:nj_book1"` or `"maid:medkit"`, or a PNG/WebP path relative to `docs/` such as `"assets/items/custom/laptop.png"`. Rerun the extractor after changing the overrides or adding textures. It rewrites generated crops and leaves custom files and override entries in place. Unassigned items display their category in the icon slot.

## Deploy for free

Package the site for hosts without directory listings:

```powershell
python docs/build.py
python -m http.server 8001 --bind 127.0.0.1 --directory dist
```

Open http://localhost:8001/. This optional copy step creates `dist/` with a data manifest, allowlisted public JSON, and item icons referenced by the generated map. No database, clock state or secrets are copied. Rerun it whenever data changes. Do not deploy the entire bot repository as a public directory.

- **GitHub Pages:** run the copy command in a Pages Actions workflow after checkout (Python 3), upload `dist` using `actions/upload-pages-artifact`, then deploy using `actions/deploy-pages`. Set Pages source to GitHub Actions and grant the workflow `pages: write` and `id-token: write`. Relative URLs work under a project subpath such as `/stalker-bot/`.
- **Cloudflare Pages:** connect the repository, select no framework, use build command `python3 docs/build.py` and output directory `dist`. Alternatively upload the generated `dist/` directory through Pages Direct Upload. No functions or paid services are required.

Tests: `node --test docs/tests/*.test.js` (Node 18+). The static site itself requires no Node installation.

## Public JSON contract

Keep files UTF-8 JSON. Web loot tables belong in `docs/data/loot_tables.json`. The copy script prefers public files in `docs/data/`, then checks the repository’s `data/`. It maintains the deployment manifest. Invalid/missing datasets fall back independently. Source labels show which ones are samples. The repository importer produces the names schema below and mirrors it into `docs/data/`. The web modules are Loot & Skinning, Dice & Checks, Stalker Roster, and Item viewer.

`npc_names.json`: all twelve canonical faction keys are required. Each value needs nonempty `first` and `last` string arrays, or a nonempty `monikers` string array. First/last pairs take precedence; moniker-only factions generate callsigns. Names are up to 150 characters per component. Optional `groups` contain compatible first/last pools; the roster selects a group before generating a name, preserving rank/title pairings.

```json
{"factions":{"loner":{"first":["Yuri"],"last":["Volkov"],"monikers":["Rust"]},"bandit":{"monikers":["Shiv"]},"duty":{"monikers":["Bastion"]},"freedom":{"monikers":["Haze"]},"military":{"monikers":["Falcon"]},"merc":{"monikers":["Rook"]},"clear_sky":{"monikers":["Reed"]},"ecologists":{"monikers":["Geiger"]},"monolith":{"monikers":["Pilgrim"]},"renegade":{"monikers":["Splinter"]},"sin":{"monikers":["Ash"]},"unisg":{"monikers":["Echo"]}}}
```

`docs/data/loot_tables.json` uses `sources` (`stash`, `corpse`, `mutant`) and seven item arrays: `junk`, `tool`, `money`, `parts`, `medical`, `mutant_parts`, `mutant_meat`. Each search rolls the source’s inclusive `roll_count`, selects a category using `category_weights`, then selects an item by its relative `weight`, with replacement. `rarity` is displayed as a readable badge and can also adjust item weights through the selected rank and tier modifiers. Optional inclusive `amount.min`–`amount.max` controls stack quantities, including ruble coins/notes. Quantities count the named units (for example, 3 × 10 Ruble note); `weight_kg` is per unit and is multiplied by quantity for the haul weight.

Mutant species are read from the `mutant_parts` and `mutant_meat` arrays, sorted, and offered alongside All Mutants. A selected species filters candidates before weighted selection. Categories without matching items are excluded before the category roll. The default mutant weights are 75 for parts and 25 for meat, with one or two draws per search. Meat tier, preparation and radiation details appear in the recovery report and copied text. Corpse faction increases the matching patch weight eightfold without excluding other items. Corpse rank and tier combine their category and rarity multipliers and add their roll bonuses; stash tiers apply their own modifiers. Higher selections favor useful categories and rarer items, including higher-denomination money. Missing or invalid modifier fields use neutral defaults. The tables contain no harvest DC or region filters. Item `note` and `tag` appear in the report and Discord copy text. Repeated item IDs aggregate within each report.

The Item viewer uses the same seven arrays. Item entries can also include `description`, `cost`, `stats`, `buffs`, and `debuffs`. These fields accept text, numbers, lists, or objects with named values.

After editing JSON or JS modules, run `python docs/build_offline.py` to regenerate `loot-fallback.js` and `offline-app.js`. `python docs/build.py` also regenerates these before packaging. HTTP uses the source ES modules; `file://` uses the same modules combined into a classic script. The legacy bot pool engine remains supported by its own API and regression tests.

## Session behavior

Generated drops and unpinned NPCs are temporary. Only the last 100 dice/check entries and up to 50 pinned NPCs are saved in this browser's localStorage, with separate versioned keys. No synchronization or network writes. Storage failures leave the session usable and show a notice. Clear Log deletes only roll history; contacts have individual Remove buttons. Clipboard buttons use the browser clipboard API with a manual fallback.

The bezel PWR and footer link lights glow while the page is visible and focused, and pulse dimly in standby. NET and header signal lights flicker for 220 ms on actions. Reduced-motion preferences replace pulsing/flicker with steady light changes. These are local UI indicators, not network connectivity measurements. The header SFX toggle defaults on and saves its preference separately in `stalkerweb.sfx.v1`. Quiet relay chirps, mechanical clicks and generation rattles use native Web Audio synthesis with no downloaded audio. Audio unlocks on a pointer or keyboard gesture; muting or leaving the page stops pending sounds. Browsers without audio or storage remain usable.

Dice supports `NdX±M` (1–100 dice, 2–100000 sides, combined modifier ±10000). Skill checks use d20 + modifier ≥ DC. Armor checks reproduce only `combat.py`'s PEN − BR classification: ≥0 full (100%), −1…−15 partial (50%), −16…−30 deflect (15%), below −30 ricochet (0%). These percentages precede any plate effects resolved by the GM.


The Dice & Checks System selector swaps one form inside a fixed viewport PDA. All systems share the latest result and the saved roll history; forms, recovery reports, contacts and history scroll inside their panels. On mobile the active system appears above history.

Artifact hunting and randomized encounters use explicit web field rules (shown on each form), not imported bot tables. An artifact sweep rolls d20 + detector modifier: meet the selected tier DC (10/15/20, or custom) to detect; meet DC + 5 for safe extraction. Detection without that margin leaves extraction unsafe. An encounter check rolls d20 + threat modifier against the location DC (sheltered 18, open Zone 14, hostile 10): below DC is quiet, meeting DC finds a nearby contact, DC + 5 brings hostile contact. Positive threat modifiers increase danger; vigilance/concealment bonuses are entered as negative modifiers.
