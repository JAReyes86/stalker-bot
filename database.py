"""SQLite persistence shared by characters and loot. No Discord dependencies."""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
import os
import sqlite3

DEFAULT_DB_PATH = Path(__file__).resolve().parent / "data" / "stalkerbot.sqlite3"

SCHEMA = """
CREATE TABLE IF NOT EXISTS user_settings (
    user_id INTEGER PRIMARY KEY,
    public_ui INTEGER NOT NULL DEFAULT 0 CHECK(public_ui IN (0, 1))
);
CREATE TABLE IF NOT EXISTS characters (
    id INTEGER PRIMARY KEY,
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    name TEXT NOT NULL CHECK(length(name) BETWEEN 1 AND 80),
    UNIQUE(guild_id, user_id, name),
    UNIQUE(id, guild_id, user_id)
);
CREATE TABLE IF NOT EXISTS active_characters (
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    character_id INTEGER NOT NULL,
    PRIMARY KEY(guild_id, user_id),
    FOREIGN KEY(character_id, guild_id, user_id)
        REFERENCES characters(id, guild_id, user_id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS character_skills (
    character_id INTEGER NOT NULL REFERENCES characters(id) ON DELETE CASCADE,
    skill TEXT NOT NULL,
    modifier INTEGER NOT NULL CHECK(modifier BETWEEN -20 AND 20),
    PRIMARY KEY(character_id, skill)
);
CREATE TABLE IF NOT EXISTS loot_items (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    category TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS inventory (
    character_id INTEGER NOT NULL REFERENCES characters(id) ON DELETE CASCADE,
    item_id TEXT NOT NULL REFERENCES loot_items(id),
    quantity INTEGER NOT NULL CHECK(quantity > 0),
    PRIMARY KEY(character_id, item_id)
);
CREATE TABLE IF NOT EXISTS loot_pools (
    id TEXT PRIMARY KEY,
    source_type TEXT NOT NULL CHECK(source_type IN ('container','stalker','mutant')),
    source_key TEXT NOT NULL,
    faction TEXT, rank TEXT, region TEXT,
    tier INTEGER CHECK(tier BETWEEN 1 AND 5),
    draws_min INTEGER NOT NULL CHECK(draws_min BETWEEN 0 AND 20),
    draws_max INTEGER NOT NULL CHECK(draws_max BETWEEN draws_min AND 20),
    harvest_dc INTEGER CHECK(harvest_dc BETWEEN 1 AND 40)
);
CREATE TABLE IF NOT EXISTS loot_drops (
    pool_id TEXT NOT NULL REFERENCES loot_pools(id) ON DELETE CASCADE,
    entry_key TEXT NOT NULL,
    item_id TEXT REFERENCES loot_items(id),
    weight INTEGER NOT NULL CHECK(weight BETWEEN 1 AND 1000000),
    quantity_min INTEGER NOT NULL CHECK(quantity_min BETWEEN 1 AND 10000),
    quantity_max INTEGER NOT NULL CHECK(quantity_max BETWEEN quantity_min AND 10000),
    PRIMARY KEY(pool_id, entry_key)
);
CREATE TABLE IF NOT EXISTS loot_rolls (
    id INTEGER PRIMARY KEY,
    request_id TEXT UNIQUE,
    character_id INTEGER NOT NULL REFERENCES characters(id),
    request_json TEXT NOT NULL,
    result_json TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""


@contextmanager
def connect(path: str | Path = DEFAULT_DB_PATH):
    """A fresh connection per operation; commit or roll back and always close."""
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    try:
        with db:
            yield db
    finally:
        db.close()


def initialize(path: str | Path = DEFAULT_DB_PATH) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with connect(path) as db:
        db.executescript(SCHEMA)


def configured_db_path() -> Path:
    return Path(os.getenv("STALKERBOT_DB_PATH") or DEFAULT_DB_PATH)


class UserSettings:
    """Visibility belongs to the invoking Discord user, across characters/guilds."""
    def __init__(self, path: str | Path = DEFAULT_DB_PATH):
        self.path = path

    def is_public(self, user_id: int) -> bool:
        with connect(self.path) as db:
            row = db.execute("SELECT public_ui FROM user_settings WHERE user_id=?", (user_id,)).fetchone()
            return bool(row[0]) if row else False

    def visibility(self, user_id: int, public: bool | None = None) -> bool:
        """Set an explicit value, or atomically toggle (including an absent row)."""
        with connect(self.path) as db:
            db.execute("BEGIN IMMEDIATE")
            if public is None:
                row = db.execute("SELECT public_ui FROM user_settings WHERE user_id=?", (user_id,)).fetchone()
                public = not bool(row[0]) if row else True
            db.execute("INSERT INTO user_settings(user_id,public_ui) VALUES (?,?) "
                       "ON CONFLICT(user_id) DO UPDATE SET public_ui=excluded.public_ui",
                       (user_id, int(public)))
            return public


class CharacterStore:
    def __init__(self, path: str | Path = DEFAULT_DB_PATH):
        self.path = path

    def register(self, guild_id: int, user_id: int, name: str) -> int:
        name = name.strip()
        if not 1 <= len(name) <= 80:
            raise ValueError("Character names must contain 1–80 characters.")
        with connect(self.path) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                cur = db.execute("INSERT INTO characters(guild_id,user_id,name) VALUES (?,?,?)",
                                 (guild_id, user_id, name))
            except sqlite3.IntegrityError as exc:
                raise ValueError("You already have a character with that name.") from exc
            character_id = cur.lastrowid
            db.execute("INSERT INTO active_characters VALUES (?,?,?) "
                       "ON CONFLICT(guild_id,user_id) DO UPDATE SET character_id=excluded.character_id",
                       (guild_id, user_id, character_id))
            return character_id

    def activate(self, guild_id: int, user_id: int, character_id: int) -> None:
        with connect(self.path) as db:
            if not db.execute("SELECT 1 FROM characters WHERE id=? AND guild_id=? AND user_id=?",
                              (character_id, guild_id, user_id)).fetchone():
                raise ValueError("That character does not belong to you in this server.")
            db.execute("INSERT INTO active_characters VALUES (?,?,?) "
                       "ON CONFLICT(guild_id,user_id) DO UPDATE SET character_id=excluded.character_id",
                       (guild_id, user_id, character_id))

    def list_characters(self, guild_id: int, user_id: int) -> list[dict]:
        with connect(self.path) as db:
            return [dict(r) for r in db.execute(
                "SELECT c.*, a.character_id IS NOT NULL AS active FROM characters c "
                "LEFT JOIN active_characters a ON a.character_id=c.id "
                "WHERE c.guild_id=? AND c.user_id=? ORDER BY c.id", (guild_id, user_id))]

    def inventory(self, guild_id: int, user_id: int) -> list[dict]:
        with connect(self.path) as db:
            active = db.execute("SELECT character_id FROM active_characters WHERE guild_id=? AND user_id=?",
                                (guild_id, user_id)).fetchone()
            if not active:
                raise ValueError("No active character. Use /character register or /character switch.")
            return [dict(r) for r in db.execute(
                "SELECT i.item_id, t.name, i.quantity FROM inventory i "
                "JOIN loot_items t ON t.id=i.item_id WHERE character_id=? ORDER BY t.name",
                (active[0],))]

    def set_skinning(self, guild_id: int, character_id: int, modifier: int) -> None:
        if not -20 <= modifier <= 20:
            raise ValueError("Skinning modifier must be between -20 and 20.")
        with connect(self.path) as db:
            if not db.execute("SELECT 1 FROM characters WHERE id=? AND guild_id=?",
                              (character_id, guild_id)).fetchone():
                raise ValueError("Character not found in this server.")
            db.execute("INSERT INTO character_skills VALUES (?, 'skinning', ?) "
                       "ON CONFLICT(character_id,skill) DO UPDATE SET modifier=excluded.modifier",
                       (character_id, modifier))
