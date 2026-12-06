# StalkerBot

StalkerBot advances the campaign Zone clock and posts ambient chatter to Discord. [StalkerWeb](https://jareyes86.github.io/stalker-web/), the browser tabletop companion, lives in a separate checkout and uses the current time in Europe/Kyiv. See [CHANGELOG.md](CHANGELOG.md) for project history and the [repository split checklist](docs/SPLIT-CHECKLIST.md) for the publishing handoff.

## StalkerBot setup

Use Python 3.10 or later. Invite the Discord bot with `bot` and `applications.commands` scopes and grant View Channel, Send Messages, and Embed Links in `#pda-newsfeed`. Privileged intents are unnecessary.

```bash
python -m venv .venv
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
# Linux/macOS: source .venv/bin/activate
python -m pip install -r requirements.txt
```

Create `.env` in the repository root (or copy `.env.example` if available):

```dotenv
DISCORD_TOKEN=your_discord_bot_token
GUILD_ID=your_numeric_server_id
PDA_DISPATCH_MIN_SECONDS=10
PDA_DISPATCH_MAX_SECONDS=1200
#1200 = 20 IRL minutes
PDA_REPLY_MIN_SECONDS=2
PDA_REPLY_MAX_SECONDS=4
# Optional: a webhook belonging to your desired newsfeed channel
PDA_WEBHOOK_URL=
```

| Variable | Required | Purpose |
| --- | --- | --- |
| `DISCORD_TOKEN` | Yes | Bot login token |
| `GUILD_ID` | Yes | Numeric server ID for slash-command registration |
| `PDA_DISPATCH_MIN_SECONDS` | No | Minimum delay before a new dispatch/conversation; default 10 seconds |
| `PDA_DISPATCH_MAX_SECONDS` | No | Maximum delay before a new dispatch/conversation; default 300 seconds |
| `PDA_REPLY_MIN_SECONDS` | No | Minimum chained reply delay; default 2 seconds |
| `PDA_REPLY_MAX_SECONDS` | No | Maximum chained reply delay; default 4 seconds |
| `PDA_WEBHOOK_URL` | No | Post dispatches through a Discord webhook using generated stalker usernames |
| `PDA_IDLE_MINUTES` | No | Minimum real minutes without successful NPC chatter before a scheduled +1 hour bump; default 10 |
| `TRADER_API_PORT` | No | HTTP API port; falls back to `PORT`, then 15160 |
| `TRADER_GM_KEY` | No | Shared key required in `X-GM-Key` for trader writes; unset permits public writes |
| `PDA_PATCH_BASE_URL` | No | Public HTTP(S) directory hosting the faction WebP patches; unset omits icons |

Keep the token and webhook URL secret. `STALKERBOT_DB_PATH` is obsolete and ignored. `discord.py`, `aiohttp`, and `python-dotenv` are runtime dependencies.

### Trader API

The bot also listens on `0.0.0.0` for `GET /api/traders` and `POST /api/traders`. The store is created at `data/trader_stocks.json`; persist this directory on the host. GET is public and CORS permits browser access. Set `TRADER_GM_KEY` to require the `X-GM-Key` header on POST; use HTTPS when exposing the API so the key is protected in transit.

The response has `traders`, `revision`, and UTC `updated_at`. Trader keys are Encyclopedia character IDs, with `defaults` and `stock` maps keyed by item ID. POST accepts `{"traders":{"barkeep":{"stock":{"beans":3}}},"revision":0}` or a complete GET response; the server generates a fresh `updated_at`. It updates only the supplied traders and fields: `stock` merges quantities, while `defaults` replaces the item list and preserves existing quantities for retained items. A new trader requires `defaults`. Counts are integers from 0 to 999999. Send the last observed revision to detect stale writes (409); omit it for unconditional writes. The existing StalkerWeb frontend currently uses browser storage and needs a separate integration to call this API.

Start the daemon from the repository root:

```bash
python bot.py
```

On Wispbyte or another lightweight Python host, use that same startup command and install `requirements.txt`. Deploy the full checkout, including `stalker_bot/`, `cogs/`, `docs/`, `assets/`, and the generated `data/` pools. Persist the writable `data/` directory across restarts.

Slash commands sync to `GUILD_ID` on startup, replacing the old guild command list. Run `/setchannel` to select `#pda-newsfeed`, including when using a webhook so channel fallback is available. A webhook posts to its own configured Discord channel; select a webhook for the same newsfeed. Webhook mode still requires the bot token and guild ID for clock commands. Invalid webhook configuration or delivery failures fall back to bot channel posting.

| Command | Purpose | Default access |
| --- | --- | --- |
| `/zonetime` | Show campaign day, time, and paused/running status | Everyone |
| `/setchannel channel` | Select the bot's newsfeed channel | Manage Server |
| `/settime day hour minute post` | Set campaign time, optionally broadcasting a correction | Manage Server |
| `/advancetime hours post` | Advance time; broadcast by default | Manage Server |
| `/pausetime` | Toggle automatic progression | Manage Server |

Command replies are private. Newsfeed posts are public and disable mentions. Discord administrators can configure command permissions.

## Import names and PDA dialogue

Run the repeatable, dependency-free importer from any directory:

```bash
python scripts/build_pda_data.py
```

It discovers XML and Lua `.script` files beneath nested, case-insensitive `gamedata` directories in both reference mods. It recognizes the shipped `Ultimaate Dialogue Expansion 2.1` spelling. Use `--source PATH` and `--output PATH` for other locations. To explicitly update a separate web checkout, pass `--web PATH` pointing to its `docs/` directory; `--no-web` suppresses that optional export. Source packs are local reference material ignored by Git; generated pools are checked in so hosting does not require the packs. Restart the bot after rebuilding.

Generated files:

- `data/npc_names.json`: twelve faction pools, with compatible first/last subgroups preserving military titles, Monolith categories and UNISG ranks. The mod's “last name” slots often contain nicknames rather than surnames. Missing factions receive a network-style moniker fallback.
- `data/pda_chatter.json`: autonomous dispatches plus structured ordered conversations, including source string IDs, faction, speaker roles, eligible ranks, topic metadata and reply delays.
- `data/pda_import_report.json`: file/encoding inventory, Lua function and translation-prefix references, name subgroup counts, character profile faction/rank/generator mappings, duplicate count and an index of dialogue/news strings with source paths. Non-broadcast quest, player-reputation and utility strings remain available here for inspection.
- With `--web PATH`, `PATH/data/npc_names.json` is also updated for the web roster, along with its manifest; chatter stays in the bot data directory.

The current source import reads **58 XML files and 3 scripts**, yielding **45,375 unique strings**, **1,622 single dispatches**, and **947 conversations** (758 alternating and 189 group). There are 34 character profile fragments and 84 repeated string IDs; deterministic path order and the last definition resolve duplicates. One incomplete chain is omitted. `dialogs.script` contains actor quest conditions; `ui_mm_faction_select.script` maps factions to name subsets; `dynamic_news_manager.script` defines the two supported ambient conversation flows.

The importer decodes UTF-8/BOM, UTF-16 and declared legacy encodings (with CP1251/CP1252 fallbacks). It extracts complete `<string id><text>` records independently, repairs bare characters in malformed text, ignores XML comments and non-string profile/includes, and never loads DTDs or executes Lua. Broken records are skipped, and chains stop at missing/unsupported turns. Unknown patterns are indexed rather than guessed into conversations. Game-state-dependent text and unresolved format placeholders are excluded from autonomous broadcasts. Only recognized spam/faction-spam and after-emission pools are eligible singles.

At each dispatch the bot has a 50% chance to select an imported conversation when one is available. The Lua `ProcessConversationTurn` flow alternates two persistent speakers with configurable **2–4 second** reply delays, substituting speaker name/first-name tokens. `StartGroupConversation` assigns a distinct speaker to the opener and every numbered response, with the same **2–4 second** reply gaps; those responses are sequential turns, not alternative reply choices. Names stay within the conversation's faction and compatible title subgroup. Speaker rank metadata uses the source's novice/trainee/experienced eligibility. Whole conversations are serialized to prevent overlapping chains; failed delivery aborts the remaining replies. Time corrections always use one dispatch. Every line receives its RP timestamp just before its delivery attempt, including a refreshed timestamp if webhook fallback takes time. Lua actor position, reputation, live NPC selection and topic cooldown simulation are not run outside the game.

The bot loads its own `data/` pools and uses built-in ambient chatter/network names if they are missing or invalid. For older installations, copy any needed pools from `docs/data/` to the bot’s `data/` directory. JSON is validated before use. Both channel and `PDA_WEBHOOK_URL` delivery support chains; a webhook failure retries that same turn through the configured channel. No live Discord messages are sent by the offline tests.

## Compact PDA dispatches and faction patches

Dispatches and every chained reply use the same compact card:

```text
[08:11] - Georg Pilgrim, Loner       (small author patch icon)
Copy. Moving out.
```

Spoken text stays in the description; each NPC card contains only the timestamp/name/faction author row (with optional small icon) and the dialogue body. There is no title, footer, metadata field or large thumbnail, including on chained replies and time corrections. Faction accent colours apply to both standalone dispatches and chains; faction metadata is retained from the existing JSON pools through both channel and webhook delivery. Private command response formatting stays unchanged.

Set `PDA_PATCH_BASE_URL` in `.env` to the **publicly accessible directory containing the patch files**, then restart the bot:

```dotenv
# Example shape; replace OWNER, REPO and BRANCH with your actual hosting values.
PDA_PATCH_BASE_URL=https://raw.githubusercontent.com/OWNER/REPO/BRANCH/assets/patches
```

A static host can use any equivalent HTTP(S) directory URL. Files must be published at that location; a local path cannot be used by Discord. Publish the bot’s patch files at the configured URL before enabling icons. The formatter appends the filename, checks that the local mapped asset exists, and rejects invalid URLs. Unset/invalid base URLs, missing local files, and factions without patches produce text-only author rows. Remote hosting availability is controlled by your host and is not probed by the bot. An optional `icon_url` on a standalone chatter entry takes precedence when it is a valid HTTP(S) URL; otherwise the faction patch is used.

All 11 supplied `.webp` patches were visually inspected. Mapping, labels, accent colours, aliases and an optional future emoji tag slot live in [`FACTION_STYLES`](stalker_bot/factions.py). To swap a patch, change its `patch` filename there, publish the replacement asset, and restart the bot to refresh its local asset checks. Files are relative to `assets/patches/`:

| Faction | Patch file |
| --- | --- |
| Loner / Free Stalker | `loners.webp` |
| Bandit | `bandits.webp` |
| Duty | `duty.webp` |
| Freedom | `freedom.webp` |
| Military | `military.webp` |
| Mercenary | `mercenary.webp` |
| Clear Sky | `clearsky.webp` |
| Ecologist | `ecologist.webp` |
| Monolith | `monolith.webp` |
| Renegade | `renegades.webp` |
| Sin | `sin.webp` |
| UNISG | No supplied patch; text-only fallback |
| Trader / Other / unknown keys | No supplied patch; text-only fallback |

The mapping includes all faction keys currently present in both imported JSON pools. Tests check the complete local WebP inventory, valid paths/headers, aliases, URL fallbacks, faction colours, compact output, Discord length limits and chained delivery.

## Persistence

The bot creates `data/state.json` on first run with Day 1, 12:00. It stores hours, minutes and the last successful NPC activity timestamp (`last_activity_at`, Unix seconds). Existing state files migrate without resetting their RP time. Each scheduled tick attempts a dispatch. It adds one RP hour only when the last successful NPC post was at least `PDA_IDLE_MINUTES` real minutes ago (default 10). With recent chatter it skips that hour bump and uses elapsed whole minutes instead. The scheduler waits a fresh randomized 10–300 seconds after each completed dispatch/conversation before starting another. Startup also waits once, so restarts do not send immediately. Long conversations do not create a backlog of catch-up starters. Pausing suspends automatic progression and chatter; explicit GM-requested posts remain available with frozen timestamps. State saves are atomic; missing/corrupt state resets to defaults. Back up this file on your host.

Chatter advances RP time at one minute per elapsed real minute, retaining sub-minute remainder across short replies. For example, `[17:01]` followed by a reply 180 seconds later becomes `[17:04]`; a reply five seconds later usually keeps the same minute. Minute 60 carries into the next hour; midnight increments the campaign day. The idle hour bump resets the elapsed-minute anchor so the preceding idle gap is not also added on top. The idle decision and entire conversation share a lock, preventing scheduled hour jumps between chained replies. Only successful delivery refreshes the idle activity timestamp.

`PDA_IDLE_MINUTES=10` controls the inactivity threshold, independently of dispatch/reply pacing. `CLOCK_TEST_MINUTES` is retired and ignored; use `PDA_DISPATCH_MIN_SECONDS` and `PDA_DISPATCH_MAX_SECONDS` for testing or tuning. Invalid, nonpositive or nonfinite idle values fall back to 10. Restarting preserves the last activity age for the idle check, but does not add offline minutes to RP time. Pausing/resuming and explicitly setting RP time reset the elapsed-minute anchor so paused time and time before a correction are not added later. Timing tests use fake clocks and mocked sends and do not modify live state.

Old SQLite files are no longer opened or modified. Existing local campaign databases are left on disk for archival purposes; no inventory/combat schema or queries remain in the daemon.

## Project structure

| Path | Purpose |
| --- | --- |
| `bot.py` | Startup, extension registration, and guild command sync |
| `cogs/` | Discord slash commands, clock scheduling, persistence, and delivery |
| `stalker_bot/` | Newsfeed selection and event templates, pacing and config, faction styling, PDA embeds, and shared helpers |
| `data/` | Generated JSON pools and ignored runtime state |
| `assets/patches/` | Faction icons used in PDA embeds |
| `docs/` | Zone lore and repository planning references |
| `scripts/` and `tests/` | Data import, newsfeed validation, and offline tests |

- Add a cog under `cogs/` with an async `setup(bot)` function and register its dotted module path in `EXTENSIONS` in [`bot.py`](bot.py).
- Add event lines to the relevant pool in [`newsfeed_events.py`](stalker_bot/newsfeed_events.py). A new weighted category also needs a default in [`bot_config.py`](stalker_bot/bot_config.py) and a generation path in [`newsfeed.py`](stalker_bot/newsfeed.py).
- Put runtime JSON pools in `data/` and validate new schemas at the point where the package loads them. Regenerate imported pools with the importer and restart the bot after changing a static pool.

## Verification

```bash
python -m compileall -q bot.py cogs stalker_bot scripts tests
python -m unittest discover -s tests -v
```

Python tests cover importer discovery/encoding/recovery, source flow adapters, generated pool contracts, stable speakers, delays, serialized chains, clock behavior and mocked channel/webhook delivery.

The bot reads pacing environment variables at startup. Restart it after changing them. Each min/max pair must be finite, positive seconds with min ≤ max; invalid pairs fall back together to their defaults. Runtime reply pacing overrides the Lua-derived timing metadata in imported JSON while preserving that metadata for source inspection. Normal Discord 429 handling remains inside discord.py. Surfaced 429/`RateLimited` errors additionally receive up to three send attempts, respecting `Retry-After`/`retry_after`, refreshing the RP timestamp per attempt, and aborting the remaining chain on exhaustion. Exhausted webhook rate limits defer delivery rather than bypassing the limit through the bot channel; later scheduled dispatches continue normally.

### Visual bot configuration

In StalkerWeb, open **Settings**, adjust the timing values, and download `bot_config.json`. Place it beside `bot.py` on the bot host. The bot checks for changes when it schedules dispatches and conversations. A scheduled delay finishes at its original time. Missing, malformed, or invalid values use defaults, including configured pacing environment values. Valid JSON settings take precedence over those environment values. The idle threshold is checked at the next scheduled dispatch. Use `/setchannel` to select the newsfeed channel. [StalkerWeb](https://jareyes86.github.io/stalker-web/)

### Newsfeed events

Add `newsfeed_weights` to `bot_config.json` to tune the mix. These are the defaults.

```json
{
  "newsfeed_weights": {
    "chatter": 74,
    "fights": 12,
    "death_reports": 3,
    "obituaries": 1,
    "loot_found": 10
  }
}
```

Weights are relative and apply once per standard Zone dispatch. `chatter` covers existing single posts and conversations. Set an entry to `0` or `false` to disable it, or use `true` for its default weight. Omitted or invalid entries use their defaults. If all entries are disabled, the feed uses existing chatter. Weight changes take effect on the next dispatch.

Set the top-level `"semetsky_chance"` in `bot_config.json` to a number from `0` to `1` to control Yury Semetsky's chance within each death report or obituary. The default is `0.05` (5%). Set it to `0` to disable his special reports. Changes take effect on the next dispatch.

The event sectors load from the South Zone and North Zone sections in [`docs/Stalker RP Regions.md`](docs/Stalker%20RP%20Regions.md). Edit that file and restart the bot to update the region list. Older deployments can still supply the reference at the root when the file in `docs/` is absent. A missing or invalid reference uses the built-in list. An optional `data/pda_event_pools.json` can override `sectors`, `callsigns`, `weapons`, `gear`, `medical`, `artifacts` and `parts` with arrays of strings. Include articles or quantities in item names, such as `"a clean AK-74"`. Missing, empty or invalid arrays use the defaults.

Run `python scripts/validate_newsfeed.py` before pushing to audit active imported strings and event templates and simulate dispatches.
