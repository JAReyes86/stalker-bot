# StalkerWeb and StalkerBot

Two independent parts support the S.T.A.L.K.E.R. tabletop game:

- **StalkerWeb (`docs/`)** is the static GitHub Pages app for interactive tabletop tools: looting and harvesting, dice rolls and checks, armor/penetration calculations, NPC generation, and local PDA messages. Tabletop interaction belongs here.
- **StalkerBot (`bot.py`)** is a lightweight Discord daemon that advances the campaign Zone clock and posts automated ambient chatter to `#pda-newsfeed`. It has no combat, attack, loot, character, inventory, or dice commands and needs no SQLite database.

The browser's displayed clock is real time in Europe/Kyiv; the bot maintains its own persistent campaign day and hour. There is no live clock synchronization between the two apps.

## StalkerWeb

For a local preview, run from the repository root:

```bash
python -m http.server 8000 --bind 127.0.0.1
```

Open [StalkerWeb locally](http://localhost:8000/docs/). The app runs entirely in the browser without the Discord daemon.

For GitHub Pages, publish the repository's `docs/` directory from your deployment branch. The existing `docs/data-manifest.json` controls public datasets; deployments without imported pools use the bundled samples. For an explicitly packaged site, the existing `python docs/build.py` command copies assets and allowlisted root `data/*.json` files to `dist/`, which can be published as a Pages artifact. See [the web documentation](docs/README.md) for JSON contracts; older examples there use `web/`, now named `docs/`.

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
CLOCK_TEST_MINUTES=0
# Optional: a webhook belonging to your desired newsfeed channel
PDA_WEBHOOK_URL=
```

| Variable | Required | Purpose |
| --- | --- | --- |
| `DISCORD_TOKEN` | Yes | Bot login token |
| `GUILD_ID` | Yes | Numeric server ID for slash-command registration |
| `CLOCK_TEST_MINUTES` | No | Omitted/`0`: randomized 2–4 real hours per tick; positive number: test interval in minutes |
| `PDA_WEBHOOK_URL` | No | Post dispatches through a Discord webhook using generated stalker usernames |

Keep the token and webhook URL secret. `STALKERBOT_DB_PATH` is obsolete and ignored. Only `discord.py` and `python-dotenv` are direct runtime dependencies; both remain necessary.

Start the daemon from the repository root:

```bash
python bot.py
```

On Wispbyte or another lightweight Python host, use that same startup command and install `requirements.txt`. Keep the source tree (including any shared `docs/data/` pools) together and persist the writable `data/` directory across restarts.

Slash commands sync to `GUILD_ID` on startup, replacing the old guild command list. Run `/setchannel` to select `#pda-newsfeed`, including when using a webhook so channel fallback is available. A webhook posts to its own configured Discord channel; select a webhook for the same newsfeed. Webhook mode still requires the bot token and guild ID for clock commands. Invalid webhook configuration or delivery failures fall back to bot channel posting.

| Command | Purpose | Default access |
| --- | --- | --- |
| `/zonetime` | Show campaign day, time, and paused/running status | Everyone |
| `/setchannel channel` | Select the bot's newsfeed channel | Manage Server |
| `/settime day hour minute post` | Set campaign time, optionally broadcasting a correction | Manage Server |
| `/advancetime hours post` | Advance time; broadcast by default | Manage Server |
| `/pausetime` | Toggle automatic progression | Manage Server |

Command replies are private. Newsfeed posts are public and disable mentions. Discord administrators can configure command permissions.

## Shared names and dialogue

The bot reads each pool independently, preferring:

1. `docs/data/npc_names.json` and `docs/data/pda_chatter.json`.
2. The corresponding root `data/*.json` file when the preferred file is absent, unreadable, malformed, or invalid.
3. Built-in ambient lines and a network speaker when no valid pool is available.

This checkout currently has neither optional names nor chatter JSON files; built-in bot chatter remains usable. Once shared datasets are supplied, restart the bot to load them. To use identical pools on both sides, publish the same validated JSON through StalkerWeb's data manifest/build process. The bot does not write to `docs/` or generate those files.

The schemas match StalkerWeb:

- Names: `{"factions": {"loner": {"first": ["Yuri"], "last": ["Volkov"]}, ...}}`. All twelve canonical faction keys are required: `loner`, `bandit`, `duty`, `freedom`, `military`, `merc`, `clear_sky`, `ecologists`, `monolith`, `renegade`, `sin`, `unisg`. Each faction needs nonempty first/last string arrays or a nonempty `monikers` array. First/last pairs take precedence. Components are at most 150 characters.
- Chatter: `{"entries": [{"type": "dialogue", "faction": "loner", "text": "Stay frosty."}]}`. Entries use `news` or `dialogue`, a canonical faction, and nonblank text of at most 3000 characters. Speakers come from the entry's faction.

Speakers appear in the dispatch embed in either delivery mode and become webhook usernames when enabled. Missing names fall back to the faction network name. Extra JSON metadata is ignored.

## Persistence and layout

The bot creates `data/state.json` on first run with Day 1, 12:00. Each automatic tick advances one in-game hour, then attempts a dispatch. Ticks occur every 2–4 real hours with a new randomized interval each time. Restarts wait for the next interval without immediately advancing time. Pausing suspends automatic progression and chatter. State saves are atomic; missing/corrupt state resets to defaults. Back up this file on your host.

| Path | Purpose |
| --- | --- |
| `docs/` | StalkerWeb assets, browser tools and public data |
| `bot.py` | Daemon startup and guild command synchronization |
| `cogs/clock.py` | Clock persistence, scheduling, status/GM commands and delivery |
| `newsfeed.py` | Shared JSON validation and speaker/dialogue selection |
| `pda.py` | PDA styling and private command/error replies |
| `data/state.json` | Runtime clock and configured channel (ignored by Git) |
| `data/items.json`, `data/loot_tables.json` | Public tabletop datasets retained for StalkerWeb |
| `tests/` | Offline daemon and JSON pool tests |

Old SQLite files are no longer opened or modified. Existing local campaign databases are left on disk for archival purposes; no inventory/combat schema or queries remain in the daemon.

## Verification

```bash
python -m compileall -q bot.py cogs pda.py newsfeed.py
python -m unittest discover -s tests -v
node --test docs/tests/engine.test.js
```

Python tests cover clock state, atomic persistence, day rollover, restart/pause behavior, command registration, PDA formatting, shared JSON schemas and fallback paths, speaker selection, channel posting, and webhook success/failure. Discord sends are mocked; tests need no credentials and do not touch live clock state. The unchanged browser tests cover tabletop calculations and public JSON validation. No XML parser or XML-specific tests exist in this checkout.
