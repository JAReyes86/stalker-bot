# StalkerWeb

Vanilla HTML, CSS and ES modules; no runtime dependencies, account, backend, or framework. The roadmap is background reference; bot scheduling, character registration and inventories are outside this web v1.

## Local preview

From the repository root:

```powershell
python -m http.server 8000 --bind 127.0.0.1
```

Open http://localhost:8000/docs/ (use HTTP, not `file://`). The standard Python server's directory listing lets the app discover existing `../data/*.json` without requesting missing optional files. The roster loads imported names from `docs/data/` through its manifest; other absent datasets use bundled samples. Run `python scripts/build_pda_data.py` to rebuild names, then reload. Zone time is real time in `Europe/Kyiv`, independent of the bot's campaign clock. The battery and signal indicators are decorative.

## Deploy for free

Package the site for hosts without directory listings:

```powershell
python docs/build.py
python -m http.server 8001 --bind 127.0.0.1 --directory dist
```

Open http://localhost:8001/. This optional copy step creates `dist/` with relative assets, a data manifest and only three allowlisted public JSON files. No database, clock state or secrets are copied. Rerun it whenever data changes. Do not deploy the entire bot repository as a public directory.

- **GitHub Pages:** run the copy command in a Pages Actions workflow after checkout (Python 3), upload `dist` using `actions/upload-pages-artifact`, then deploy using `actions/deploy-pages`. Set Pages source to GitHub Actions and grant the workflow `pages: write` and `id-token: write`. Relative URLs work under a project subpath such as `/stalker-bot/`.
- **Cloudflare Pages:** connect the repository, select no framework, use build command `python3 docs/build.py` and output directory `dist`. Alternatively upload the generated `dist/` directory through Pages Direct Upload. No functions or paid services are required.

Tests: `node --test docs/tests/*.test.js` (Node 18+). The static site itself requires no Node installation.

## Public JSON contract

Keep files UTF-8 JSON. Source files belong in the repository's `data/`, not `docs/`. The copy script maintains the deployment manifest. Invalid/missing datasets fall back independently; source labels show which ones are samples. The repository importer produces the names schema below and mirrors it into `docs/data/`. The bot owns the automated Discord newsfeed; this site has only Loot & Skinning, Dice & Checks, and Stalker Roster tabs.

`npc_names.json`: all twelve canonical faction keys are required. Each value needs nonempty `first` and `last` string arrays, or a nonempty `monikers` string array. First/last pairs take precedence; moniker-only factions generate callsigns. Names are up to 150 characters per component. Optional `groups` contain compatible first/last pools; the roster selects a group before generating a name, preserving rank/title pairings.

```json
{"factions":{"loner":{"first":["Yuri"],"last":["Volkov"],"monikers":["Rust"]},"bandit":{"monikers":["Shiv"]},"duty":{"monikers":["Bastion"]},"freedom":{"monikers":["Haze"]},"military":{"monikers":["Falcon"]},"merc":{"monikers":["Rook"]},"clear_sky":{"monikers":["Reed"]},"ecologists":{"monikers":["Geiger"]},"monolith":{"monikers":["Pilgrim"]},"renegade":{"monikers":["Splinter"]},"sin":{"monikers":["Ash"]},"unisg":{"monikers":["Echo"]}}}
```

`loot_tables.json` uses the **existing bot schema**, unchanged:

```json
{"items":[{"id":"supplies:bandage","name":"Bandage","category":"medical"}],"pools":[{"id":"container_stash","source_type":"container","source_key":"stash","draws_min":1,"draws_max":3,"drops":[{"key":"bandage","item_id":"supplies:bandage","weight":3,"min":1,"max":2,"notes":"Sealed pack"},{"key":"empty","weight":1}]}]}
```

Pool source types: `container`, `stalker`, `mutant`; source keys populate the UI directly. Optional exact-match filters: `faction`, `rank`, `region`, integer `tier`. Use lowercase canonical values; null/omitted filters are wildcards. All matching pools stack. Each pool draws an inclusive `draws_min`–`draws_max` count (0–100), with replacement using positive relative weights. Quantity defaults to 1; inclusive positive integer `min`/`max` up to 100000. Missing/null `item_id` means empty. Mutants require numeric `harvest_dc`; each search rolls d20 + skinning against the highest matched DC, gating the entire harvest. Natural 1/20 have no automatic effect. Searches repeat the complete operation 1–20 times. There is no invented luck bonus.

Optional `condition` and `notes` strings on drops/items display verbatim; otherwise condition is explicitly left to the GM. Equal item/notes entries aggregate. Equipment names resolve through optional `items.json`: `{ "weapons": { "ak74": { "name": "AK-74" } } }`, using ID `weapons:ak74`. Inline loot item names take precedence; unknown IDs remain visible.

## Session behavior

Generated drops and unpinned NPCs are temporary. Only the last 100 dice/check entries and up to 50 pinned NPCs are saved in this browser's localStorage, with separate versioned keys. No synchronization or network writes. Storage failures leave the session usable and show a notice. Clear Log deletes only roll history; contacts have individual Remove buttons. Clipboard buttons use the browser clipboard API with a manual fallback.

The bezel PWR and footer link lights glow while the page is visible and focused, and pulse dimly in standby. NET and header signal lights flicker for 220 ms on actions. Reduced-motion preferences replace pulsing/flicker with steady light changes. These are local UI indicators, not network connectivity measurements. The header SFX toggle defaults on and saves its preference separately in `stalkerweb.sfx.v1`. Quiet relay chirps, mechanical clicks and generation rattles use native Web Audio synthesis with no downloaded audio. Audio unlocks on a pointer or keyboard gesture; muting or leaving the page stops pending sounds. Browsers without audio or storage remain usable.

Dice supports `NdX±M` (1–100 dice, 2–100000 sides, combined modifier ±10000). Skill checks use d20 + modifier ≥ DC. Armor checks reproduce only `combat.py`'s PEN − BR classification: ≥0 full (100%), −1…−15 partial (50%), −16…−30 deflect (15%), below −30 ricochet (0%). These percentages precede any plate effects resolved by the GM.


The Dice & Checks System selector swaps one form inside a fixed viewport PDA. All systems share the latest result and the saved roll history; forms, recovery reports, contacts and history scroll inside their panels. On mobile the active system appears above history.

Artifact hunting and randomized encounters use explicit web field rules (shown on each form), not imported bot tables. An artifact sweep rolls d20 + detector modifier: meet the selected tier DC (10/15/20, or custom) to detect; meet DC + 5 for safe extraction. Detection without that margin leaves extraction unsafe. An encounter check rolls d20 + threat modifier against the location DC (sheltered 18, open Zone 14, hostile 10): below DC is quiet, meeting DC finds a nearby contact, DC + 5 brings hostile contact. Positive threat modifiers increase danger; vigilance/concealment bonuses are entered as negative modifiers.
