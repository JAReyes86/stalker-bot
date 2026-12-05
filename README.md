# StalkerWeb and StalkerBot

See the [changelog](CHANGELOG.md) for project milestones, features, and fixes.

Two independent parts support the S.T.A.L.K.E.R. tabletop game:

- **StalkerWeb (`docs/`)** is the static GitHub Pages app for interactive tabletop tools: looting and harvesting, dice rolls and checks, armor/penetration calculations, and NPC generation. Tabletop interaction belongs here.
- **StalkerBot (`bot.py`)** is a lightweight Discord daemon that advances the campaign Zone clock and posts automated ambient chatter to `#pda-newsfeed`. It has no combat, attack, loot, character, inventory, or dice commands and needs no SQLite database.

The browser's displayed clock is real time in Europe/Kyiv; the bot maintains its own persistent campaign day and hour. There is no live clock synchronization between the two apps.

## StalkerWeb

For a local preview, run from the repository root:

```bash
python -m http.server 8000 --bind 127.0.0.1
```

Open [StalkerWeb locally](http://localhost:8000/docs/). The app runs entirely in the browser without the Discord daemon.

For GitHub Pages, publish the repository's `docs/` directory from your deployment branch. The existing `docs/data-manifest.json` controls public datasets; deployments without imported pools use the bundled samples. For an explicitly packaged site, the existing `python docs/build.py` command copies assets and allowlisted root `data/*.json` files to `dist/`, which can be published as a Pages artifact. See [the web documentation](docs/README.md) for JSON contracts.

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
| `PDA_PATCH_BASE_URL` | No | Public HTTP(S) directory hosting the faction WebP patches; unset omits icons |

Keep the token and webhook URL secret. `STALKERBOT_DB_PATH` is obsolete and ignored. Only `discord.py` and `python-dotenv` are direct runtime dependencies; both remain necessary.

Start the daemon from the repository root:

```bash
python bot.py
```

On Wispbyte or another lightweight Python host, use that same startup command and install `requirements.txt`. Keep the source tree (including generated `data/` pools) together and persist the writable `data/` directory across restarts.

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

It discovers XML and Lua `.script` files beneath nested, case-insensitive `gamedata` directories in both reference mods. It recognizes the shipped `Ultimaate Dialogue Expansion 2.1` spelling. Use `--source PATH`, `--output PATH`, `--web PATH` or `--no-web` for other locations. Source packs are local reference material ignored by Git; generated pools are checked in so hosting does not require the packs. Restart the bot after rebuilding.

Generated files:

- `data/npc_names.json`: twelve faction pools, with compatible first/last subgroups preserving military titles, Monolith categories and UNISG ranks. The mod's “last name” slots often contain nicknames rather than surnames. Missing factions receive a network-style moniker fallback.
- `data/pda_chatter.json`: autonomous dispatches plus structured ordered conversations, including source string IDs, faction, speaker roles, eligible ranks, topic metadata and reply delays.
- `data/pda_import_report.json`: file/encoding inventory, Lua function and translation-prefix references, name subgroup counts, character profile faction/rank/generator mappings, duplicate count and an index of dialogue/news strings with source paths. Non-broadcast quest, player-reputation and utility strings remain available here for inspection.
- `docs/data/npc_names.json`: identical names for the web roster. The importer updates its manifest; chatter stays in the bot's data directory.

The current source import reads **58 XML files and 3 scripts**, yielding **45,375 unique strings**, **1,622 single dispatches**, and **947 conversations** (758 alternating and 189 group). There are 34 character profile fragments and 84 repeated string IDs; deterministic path order and the last definition resolve duplicates. One incomplete chain is omitted. `dialogs.script` contains actor quest conditions; `ui_mm_faction_select.script` maps factions to name subsets; `dynamic_news_manager.script` defines the two supported ambient conversation flows.

The importer decodes UTF-8/BOM, UTF-16 and declared legacy encodings (with CP1251/CP1252 fallbacks). It extracts complete `<string id><text>` records independently, repairs bare characters in malformed text, ignores XML comments and non-string profile/includes, and never loads DTDs or executes Lua. Broken records are skipped, and chains stop at missing/unsupported turns. Unknown patterns are indexed rather than guessed into conversations. Game-state-dependent text and unresolved format placeholders are excluded from autonomous broadcasts. Only recognized spam/faction-spam and after-emission pools are eligible singles.

At each dispatch the bot has a 50% chance to select an imported conversation when one is available. The Lua `ProcessConversationTurn` flow alternates two persistent speakers with configurable **2–4 second** reply delays, substituting speaker name/first-name tokens. `StartGroupConversation` assigns a distinct speaker to the opener and every numbered response, with the same **2–4 second** reply gaps; those responses are sequential turns, not alternative reply choices. Names stay within the conversation's faction and compatible title subgroup. Speaker rank metadata uses the source's novice/trainee/experienced eligibility. Whole conversations are serialized to prevent overlapping chains; failed delivery aborts the remaining replies. Time corrections always use one dispatch. Every line receives its RP timestamp just before its delivery attempt, including a refreshed timestamp if webhook fallback takes time. Lua actor position, reputation, live NPC selection and topic cooldown simulation are not run outside the game.

The bot prefers root `data/` pools, falls back to `docs/data/` for older installations, then uses built-in ambient chatter/network names. JSON is validated before use. Both channel and `PDA_WEBHOOK_URL` delivery support chains; a webhook failure retries that same turn through the configured channel. No live Discord messages are sent by the offline tests.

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

A static host can use any equivalent HTTP(S) directory URL. Files must be published at that location; a local path cannot be used by Discord. GitHub Pages publishing only `docs/` does not automatically publish the root `assets/` folder: host/copy the patches into your published site before using its URL. The formatter appends the filename, checks that the local mapped asset exists, and rejects invalid URLs. Unset/invalid base URLs, missing local files, and factions without patches produce text-only author rows. Remote hosting availability is controlled by your host and is not probed by the bot. An optional `icon_url` on a standalone chatter entry takes precedence when it is a valid HTTP(S) URL; otherwise the faction patch is used.

All 11 supplied `.webp` patches were visually inspected. Mapping, labels, accent colours, aliases and an optional future emoji tag slot live in **`factions.py`**, under `FACTION_STYLES`. To swap a patch, change its `patch` filename there and publish the replacement asset. Files are relative to `assets/patches/`:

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

## Persistence and layout

The bot creates `data/state.json` on first run with Day 1, 12:00. It stores hours, minutes and the last successful NPC activity timestamp (`last_activity_at`, Unix seconds). Existing state files migrate without resetting their RP time. Each scheduled tick attempts a dispatch. It adds one RP hour only when the last successful NPC post was at least `PDA_IDLE_MINUTES` real minutes ago (default 10). With recent chatter it skips that hour bump and uses elapsed whole minutes instead. The scheduler waits a fresh randomized 10–300 seconds after each completed dispatch/conversation before starting another. Startup also waits once, so restarts do not send immediately. Long conversations do not create a backlog of catch-up starters. Pausing suspends automatic progression and chatter; explicit GM-requested posts remain available with frozen timestamps. State saves are atomic; missing/corrupt state resets to defaults. Back up this file on your host.

Chatter advances RP time at one minute per elapsed real minute, retaining sub-minute remainder across short replies. For example, `[17:01]` followed by a reply 180 seconds later becomes `[17:04]`; a reply five seconds later usually keeps the same minute. Minute 60 carries into the next hour; midnight increments the campaign day. The idle hour bump resets the elapsed-minute anchor so the preceding idle gap is not also added on top. The idle decision and entire conversation share a lock, preventing scheduled hour jumps between chained replies. Only successful delivery refreshes the idle activity timestamp.

`PDA_IDLE_MINUTES=10` controls the inactivity threshold, independently of dispatch/reply pacing. `CLOCK_TEST_MINUTES` is retired and ignored; use `PDA_DISPATCH_MIN_SECONDS` and `PDA_DISPATCH_MAX_SECONDS` for testing or tuning. Invalid, nonpositive or nonfinite idle values fall back to 10. Restarting preserves the last activity age for the idle check, but does not add offline minutes to RP time. Pausing/resuming and explicitly setting RP time reset the elapsed-minute anchor so paused time and time before a correction are not added later. Timing tests use fake clocks and mocked sends and do not modify live state.

| Path | Purpose |
| --- | --- |
| `docs/` | StalkerWeb assets, browser tools and public data |
| `bot.py` | Daemon startup and guild command synchronization |
| `cogs/clock.py` | Clock persistence, scheduling, status/GM commands and delivery |
| `newsfeed.py` | Imported JSON validation, speaker selection and conversation planning |
| `pda.py` | PDA styling and private command/error replies |
| `data/state.json` | Runtime clock and configured channel (ignored by Git) |
| `data/items.json`, `data/loot_tables.json` | Public tabletop datasets retained for StalkerWeb |
| `tests/` | Offline daemon and JSON pool tests |

Old SQLite files are no longer opened or modified. Existing local campaign databases are left on disk for archival purposes; no inventory/combat schema or queries remain in the daemon.

## Verification

```bash
python -m compileall -q bot.py cogs pda.py newsfeed.py factions.py pacing.py scripts
python -m unittest discover -s tests -v
node --test docs/tests/*.test.js
```

Python tests cover importer discovery/encoding/recovery, source flow adapters, generated pool contracts, stable speakers, delays, serialized chains, clock behavior and mocked channel/webhook delivery. Browser tests cover tabletop calculations and the three-tab/no-feed contract. A local browser smoke test verified loot generation, dice rolls and imported roster generation with no console warnings or errors.

Pacing settings are read on startup by `pacing.py`; restart the bot after changing them. Each min/max pair must be finite, positive seconds with min ≤ max; invalid pairs fall back together to their defaults. Runtime reply pacing overrides the Lua-derived timing metadata in imported JSON while preserving that metadata for source inspection. Normal Discord 429 handling remains inside discord.py. Surfaced 429/`RateLimited` errors additionally receive up to three send attempts, respecting `Retry-After`/`retry_after`, refreshing the RP timestamp per attempt, and aborting the remaining chain on exhaustion. Exhausted webhook rate limits defer delivery rather than bypassing the limit through the bot channel; later scheduled dispatches continue normally.

### Visual bot configuration

In StalkerWeb, open **Settings**, adjust the timing values, and download `bot_config.json`. Place it beside `bot.py` on the bot host. The bot rereads the file as it schedules dispatches and conversations; a currently scheduled delay finishes before changes take effect. Missing, malformed, or invalid values fall back to the existing defaults (including configured pacing environment values). The JSON file takes precedence over those environment values for valid fields. The idle threshold is checked at the next scheduled dispatch, not continuously. Channel selection remains `/setchannel`; faction filters are not currently supported. Discord rate-limit backoff remains enabled.
