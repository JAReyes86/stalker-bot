# Repository split checklist

The split uses the existing sibling `stalker-bot` and `stalker-web` checkouts. Paths below are relative to each checkout.

## StalkerBot

- Keep `bot.py`, `bot_config.py`, `factions.py`, `newsfeed.py`, `pacing.py`, `pda.py`, `cogs/`, `requirements.txt`, and `tests/`.
- Keep `data/npc_names.json`, `data/pda_chatter.json`, `data/pda_import_report.json`, `assets/patches/`, and `scripts/build_pda_data.py`.
- Keep the root `README.md`, `CHANGELOG.md` and a suitable `.gitignore`; use the standalone bot overview. The local `.env.example` is ignored and not tracked: add a sanitized example if desired. Create `.env` privately and preserve `data/state.json` on the bot host, never in a public repository.
- Remove `docs/`, `scripts/extract_item_icons.py`, `scripts/item_icon_aliases.json`, `data/items.json`, and `data/loot_tables.json` from the bot repository after copying and checking them. The last two are legacy tabletop data. Their copies are in the web checkout.

## StalkerWeb

- Keep `docs/` in full, including its HTML, CSS, JS, data, generated icons, build scripts, tests and `tests/fixtures/`. Keep `scripts/extract_item_icons.py` and `scripts/item_icon_aliases.json` at the repository root, alongside `docs/`. This preserves the documented commands and extractor paths. Copy `docs/README.md` to the new root as its README, preserving the original too.
- Keep an appropriate `.gitignore` and optionally the shared historical `CHANGELOG.md`. `docs/data/loot_tables.json` is the web category table; it differs from the legacy root `data/loot_tables.json`. The latter is retained as `docs/tests/fixtures/legacy-loot-tables.json` for web engine regression tests. The old `data/items.json` is preserved in `archive/legacy-items.json` outside the published site.
- Remove bot Python modules, `cogs/`, bot `tests/`, `requirements.txt`, `assets/patches/`, `scripts/build_pda_data.py`, and root `data/` from the web repository after copying and checking. Do not publish `.env` or campaign state.

## Shared contracts and local material

- The two `npc_names.json` files are independent copies. The bot importer writes only bot data by default; use `--web PATH` pointing to the web checkout's `docs/` to update its name copy and manifest explicitly, or copy the JSON manually. PDA chatter remains private to the bot.
- StalkerWeb exports `bot_config.json`; place that file beside `bot.py` manually. Neither application reads the other checkout at runtime.
- `STALKER RP FILES/` is ignored local source material: the bot importer and web icon extractor each need relevant packs only when regenerating data. Keep or supply it separately as needed; it is not required to run either application. `.venv/`, `__pycache__/`, `.tmp-web-check/`, and `dist/` are local or generated artifacts, not source. Rebuild `dist/` in the web checkout.
## Publishing handoff

- Both checkouts have an existing GitHub remote. Review and commit the local changes in each checkout before pushing.
- Deploy StalkerWeb from `JAReyes86/stalker-web`. For GitHub Pages with the default project URL, update bookmarks, Discord pins and documentation from `https://jareyes86.github.io/stalker-bot/` to `https://jareyes86.github.io/stalker-web/`. Use the actual configured URL for a custom domain or Cloudflare Pages. Retire the old bot-repo Pages deployment once the new site is reachable.
- Keep the bot host pointed at `JAReyes86/stalker-bot` with `python bot.py` as the startup command. Preserve its private environment settings and `data/state.json`.
- If faction patches are enabled, verify the bot host's `PDA_PATCH_BASE_URL` serves the eleven WebP files in the bot's `assets/patches/`. Replace any old site URL with the bot's asset host or, for a publicly readable GitHub branch, `https://raw.githubusercontent.com/JAReyes86/stalker-bot/BRANCH/assets/patches` (replace `BRANCH`).
