# StalkerBot: S.T.A.L.K.E.R. Roleplay System Automation Bot

A modular Python Discord bot for a S.T.A.L.K.E.R. tabletop RPG server. StalkerBot
tracks individual characters, persistent inventories, and d20-based actions through
PDA-styled slash commands.

## StalkerWeb PDA

The companion static web app in [`web/`](web/README.md) provides dispatches, weighted
loot and skinning, tabletop dice/checks, and a faction NPC scratchpad. Preview with
`python -m http.server 8000 --bind 127.0.0.1` from this folder, then open
`http://localhost:8000/web/`. See the web README for JSON schemas and free deployment.

## Features

- Zone clock with automatic PDA newsfeed dispatches.
- Combat resolution for accuracy, penetration, damage, and armor wear.
- Character registration and active-character switching.
- Persistent SQLite inventories and character skinning modifiers.
- Weighted loot from containers, dead stalkers, and mutant harvesting.
- Per-user response visibility, private by default.

## Quick start

Requires Python 3.10+ and a Discord bot token. Invite the bot to your server with the
`bot` and `applications.commands` scopes, and allow it to view channels, send messages,
and embed links in the channels where it will be used. Privileged intents are not
required.

From the repository folder, create a virtual environment and install dependencies.

**Windows PowerShell**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

**macOS / Linux**

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
```

Edit `.env` with your bot token and server ID, then start the bot:

```bash
python bot.py
```

Slash commands sync to the configured server on startup. Restart the bot after
changing configuration or adding commands.

| Variable | Required | Purpose |
| --- | --- | --- |
| `DISCORD_TOKEN` | Yes | Your Discord bot token; keep it secret |
| `GUILD_ID` | Yes | Numeric Discord server ID for command registration |
| `CLOCK_TEST_MINUTES` | No | `0` or omitted: normal timing; positive values: testing interval in minutes |
| `STALKERBOT_DB_PATH` | No | SQLite path; defaults to `data/stalkerbot.sqlite3` beside the source code |

Relative database overrides are resolved from the working directory. Run the bot
from this repository folder for consistent paths.

## Commands

| Command | Purpose | Access |
| --- | --- | --- |
| `/character register name` | Create a character and make it active | Everyone |
| `/character switch character_id` | Activate one of your characters | Owner |
| `/character list` | List your characters and IDs | Owner |
| `/character inventory` | Show your active character's inventory | Owner |
| `/character skinning character_id modifier` | Set a skinning modifier from -20 to +20 | Manage Server |
| `/loot container kind` | Roll a stash, crate, cache, or locker | Manage Server |
| `/loot stalker` | Roll loot from a dead stalker | Manage Server |
| `/loot mutant species` | Roll a skinning check and mutant parts | Manage Server |
| `/attack` | Resolve a shot and armor wear | Everyone |
| `/checkitem item` | Look up combat equipment | Everyone |
| `/settings visibility` | Toggle or set response visibility | Everyone |
| `/setchannel channel` | Configure the PDA newsfeed channel | GM default permissions |
| `/settime`, `/advancetime`, `/pausetime` | Manage the Zone clock | GM default permissions |

Loot and skinning permissions are checked at execution. Clock commands use Discord's
default Manage Server permissions, which server administrators can configure.
Character names must contain 1–80 characters and be unique per owner in a server.

Try these after starting the bot:

```text
/character register name:Strelok
/loot container kind:stash
/loot stalker faction:military rank:veteran tier:3 preview:false
/loot mutant species:boar
/character inventory
```

Loot commands default to `preview:true`. Set `preview:false` to roll and grant items.
Granting after a preview makes a **new roll**; it does not claim the previewed result.
Optional `target` selects another member's active character. Optional `character_id`
selects a character owned by that target in the same server. Both default to the
invoking user's active character when omitted.

## PDA styling and privacy

Responses share the newsfeed's olive palette, `📟 PDA // <MODULE>` header, inline-code
values, status quotes, and `S.T.A.L.K.E.R. network • stay frosty` footer.

```text
/settings visibility public:true
/settings visibility public:false
/settings visibility
```

`public:true` enables **Show UI to others**; `public:false` keeps responses ephemeral
(**Only you can see this**). Omit `public` on `/settings visibility` to toggle the saved
setting. The confirmation uses the new visibility.

Preferences apply to the invoking Discord user across their characters and servers
in this bot's database. A GM looting for another member uses the GM's preference.
Character register/switch/list/inventory, all loot commands, `/attack`, and `/checkitem`
accept a one-command `public` override without changing the saved preference:

```text
/character inventory public:false
/loot container kind:stash public:true
```

Skinning and clock commands use the saved preference. Visibility changes affect new
responses only. Scheduled dispatches and explicitly requested newsfeed posts always
appear in the configured channel.

## Loot rules and customization

Seed definitions live in `data/loot_tables.json`. Combat equipment is imported from
`data/items.json` using namespaced IDs such as `ammo:545_fmj` and `weapons:ak74`.

- **Containers:** `stash`, `crate`, `cache`, and `locker`. A cache in `yantar` has a
  seeded regional bonus.
- **Dead stalkers:** the `corpse` source accepts optional faction, rank, region, and
  tier filters. Seeded bonuses cover `bandit`, `military`, `veteran`, and exact tier `3`.
- **Mutants:** `blind_dog`, `boar`, `flesh`, and `bloodsucker`. Harvesting succeeds when
  `d20 + skinning modifier >= DC`; missing skill means +0. Seed DCs are 10, 12, 10,
  and 16 respectively. Natural 1 and 20 have no automatic skill-check effect.

Each matching pool rolls its inclusive draw-count range. Draws select entries by
relative weight **with replacement**, then roll inclusive quantity ranges. Duplicate
items aggregate. A missing/null `item_id` represents an empty draw.

Filters use exact matches combined with AND; omitted conditions in a pool are
wildcards. Incoming source keys and text filters are normalized to lowercase; use
lowercase values in seed data. **All matching pools stack**, so base, faction, rank,
and tier bonuses can all contribute. Tiers have no implicit ordering. Unknown
filters still permit unconditional pools; unknown source keys return an error.
The highest matched mutant DC gates the entire harvest with one check.

Edit seed JSON before first startup, or edit SQLite rows for an existing campaign.
Startup inserts missing seed rows while preserving existing database edits. Editing
or removing an existing JSON entry does not update or delete its database row.
Restart to insert newly added entries. Custom drops must reference existing item IDs;
SQLite enforces weight, quantity, draw-count, and DC constraints. Empty matched pools
fail without granting partial loot.

Inventory grants and audit records commit together. Repeated delivery of the same
Discord interaction returns its original result without granting items twice.
New command invocations always make new rolls. Previews are audited without changing
inventory.

V1 leaves physical container/corpse depletion, currency, encumbrance, and per-item
condition to GMs. Ammo quantities are individual rounds; supplies and parts are
individual units. Gear is stored as item counts. Seed weights and harvesting DCs are
house defaults to review for your campaign.

## Project layout and persistence

| Path | Purpose |
| --- | --- |
| `bot.py` | Startup, extension loading, and guild command sync |
| `cogs/` | Discord command and newsfeed integration |
| `combat.py` | Combat calculations |
| `loot.py` | Independent loot service and seed loading |
| `database.py` | SQLite schema, connections, characters, and settings |
| `pda.py` | Shared embeds, pagination, visibility, and error responses |
| `data/items.json` | Tracked combat item definitions |
| `data/loot_tables.json` | Tracked loot seed definitions |
| `tests/` | Offline unit and integration tests |

SQLite initializes automatically. Tables are `characters`, `active_characters`,
`character_skills`, `inventory`, `loot_items`, `loot_pools`, `loot_drops`, `loot_rolls`,
and `user_settings`. Missing visibility settings default to private. Startup adds
missing tables without clearing campaign data.

The clock persists separately in `data/state.json`, which is created on first run.
A fresh clock starts at Day 1, 12:00. Automatic ticks advance one in-game hour every
2–4 real hours. Restarting does not immediately advance the clock.

`.env`, SQLite files, clock state, virtual environments, logs, and local reference
material are ignored by Git. Keep `.env.example` and JSON seed definitions tracked.
Back up the runtime database and clock state separately; audit records currently have
no automatic pruning. If a token was committed previously, rotate it—adding an ignore
rule does not remove secrets from Git history.

For new commands, use `pda.defer(interaction, public)` before slow work, followed by
`pda.send(...)` or `pda.send_pages(...)`. The helper preserves the resolved visibility
through followups and errors. Use `pda.PDAGroup` or delegate cog errors to
`pda.command_error`. Channel broadcasts use `pda.embed(...)` with `channel.send`.
The loot service accepts a stable `request_id` for retry protection outside Discord.

## Tests

Install dependencies, then run:

```bash
python -m unittest discover -s tests -v
```

Tests use temporary SQLite databases and mocked Discord interactions. They cover
combat math, loot weights and filters, harvesting, character isolation, persistence,
rollback, replay protection, migrations, permissions, PDA styling, and visibility.
They do not log in to Discord or modify live campaign state.
