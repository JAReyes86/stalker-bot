"""Seedable weighted loot service. Pools that match the context stack additively."""
from __future__ import annotations

from dataclasses import asdict, dataclass
import json
from pathlib import Path
import random

from database import DEFAULT_DB_PATH, connect, initialize

SEED_PATH = Path(__file__).resolve().parent / "data" / "loot_tables.json"


def seed_database(path=DEFAULT_DB_PATH, seed_path=SEED_PATH) -> None:
    """Insert missing seed rows only: restarts preserve GM edits to existing rows."""
    initialize(path)
    seed = json.loads(Path(seed_path).read_text(encoding="utf-8"))
    catalog = json.loads((SEED_PATH.parent / "items.json").read_text(encoding="utf-8"))
    with connect(path) as db:
        for category, items in catalog.items():
            for key, item in items.items():
                db.execute("INSERT INTO loot_items VALUES (?,?,?) ON CONFLICT(id) DO NOTHING",
                           (f"{category}:{key}", item["name"], category))
        for item in seed["items"]:
            db.execute("INSERT INTO loot_items VALUES (?,?,?) ON CONFLICT(id) DO NOTHING",
                       (item["id"], item["name"], item["category"]))
        for pool in seed["pools"]:
            db.execute("INSERT INTO loot_pools VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO NOTHING",
                       (pool["id"], pool["source_type"], pool["source_key"], pool.get("faction"),
                        pool.get("rank"), pool.get("region"), pool.get("tier"),
                        pool["draws_min"], pool["draws_max"], pool.get("harvest_dc")))
            for drop in pool["drops"]:
                db.execute("INSERT INTO loot_drops VALUES (?,?,?,?,?,?) "
                           "ON CONFLICT(pool_id,entry_key) DO NOTHING",
                           (pool["id"], drop["key"], drop.get("item_id"), drop["weight"],
                            drop.get("min", 1), drop.get("max", 1)))


@dataclass
class LootResult:
    character_id: int
    character_name: str
    source_type: str
    source_key: str
    preview: bool
    pools: list[str]
    items: list[dict]
    natural_roll: int | None = None
    skill_modifier: int = 0
    harvest_dc: int | None = None
    harvest_success: bool | None = None


class LootService:
    def __init__(self, path=DEFAULT_DB_PATH):
        self.path = path

    def roll(self, guild_id: int, user_id: int, source_type: str, source_key: str, *,
             character_id: int | None = None, faction: str | None = None,
             rank: str | None = None, region: str | None = None, tier: int | None = None,
             preview: bool = True, request_id: str | None = None, rng=None) -> LootResult:
        """Resolve an explicit owned character or the user's active character atomically.

        The caller handles GM authorization. All identifiers are scoped to guild and
        owner here. Replaying a request ID returns its original result, never a grant.
        New IDs always roll again; physical corpse/container depletion is out of scope.
        """
        if source_type not in {"container", "stalker", "mutant"}:
            raise ValueError("Unknown loot source type.")
        source_key = source_key.strip().lower()
        context = {k: v.strip().lower() if isinstance(v, str) else v for k, v in
                   dict(faction=faction, rank=rank, region=region, tier=tier).items()}
        if tier is not None and (type(tier) is not int or not 1 <= tier <= 5):
            raise ValueError("Tier must be between 1 and 5.")
        request = json.dumps([guild_id, user_id, character_id, source_type, source_key, context, preview],
                             sort_keys=True)
        rng = rng if rng is not None else random.SystemRandom()
        with connect(self.path) as db:
            db.execute("BEGIN IMMEDIATE")
            if request_id is not None:
                previous = db.execute("SELECT request_json,result_json FROM loot_rolls WHERE request_id=?",
                                      (request_id,)).fetchone()
                if previous:
                    if previous["request_json"] != request:
                        raise ValueError("This request ID was already used for a different roll.")
                    return LootResult(**json.loads(previous["result_json"]))
            if character_id is None:
                active = db.execute("SELECT character_id FROM active_characters WHERE guild_id=? AND user_id=?",
                                    (guild_id, user_id)).fetchone()
                if not active:
                    raise ValueError("No active character. Use /character register or /character switch.")
                character_id = active[0]
            character = db.execute("SELECT * FROM characters WHERE id=? AND guild_id=? AND user_id=?",
                                   (character_id, guild_id, user_id)).fetchone()
            if not character:
                raise ValueError("Character not found for that owner in this server.")
            pools = [p for p in db.execute(
                "SELECT * FROM loot_pools WHERE source_type=? AND source_key=? ORDER BY id",
                (source_type, source_key))
                if all(p[k] is None or p[k] == v for k, v in context.items())]
            if not pools:
                raise ValueError("No matching loot pool. Check data/loot_tables.json for source keys and filters.")
            result = LootResult(character_id, character["name"], source_type, source_key,
                                preview, [p["id"] for p in pools], [])
            if source_type == "mutant":
                dcs = [p["harvest_dc"] for p in pools if p["harvest_dc"] is not None]
                if not dcs:
                    raise ValueError("Mutant pools must define a harvest_dc.")
                skill = db.execute("SELECT modifier FROM character_skills "
                                   "WHERE character_id=? AND skill='skinning'", (character_id,)).fetchone()
                result.skill_modifier = skill[0] if skill else 0
                result.natural_roll = rng.randint(1, 20)
                result.harvest_dc = max(dcs)
                result.harvest_success = result.natural_roll + result.skill_modifier >= result.harvest_dc
            totals = {}
            # Validate every matched pool even if the harvest fails.
            for pool in pools:
                drops = db.execute("SELECT d.*, i.name FROM loot_drops d LEFT JOIN loot_items i "
                                   "ON i.id=d.item_id WHERE pool_id=? ORDER BY entry_key", (pool["id"],)).fetchall()
                if not drops:
                    raise ValueError(f"Loot pool {pool['id']} has no weighted entries.")
                if result.harvest_success is False:
                    continue
                for _ in range(rng.randint(pool["draws_min"], pool["draws_max"])):
                    drop = rng.choices(drops, weights=[d["weight"] for d in drops], k=1)[0]
                    if drop["item_id"] is not None:
                        item = totals.setdefault(drop["item_id"], dict(item_id=drop["item_id"],
                                                                      name=drop["name"], quantity=0))
                        item["quantity"] += rng.randint(drop["quantity_min"], drop["quantity_max"])
            result.items = sorted(totals.values(), key=lambda item: item["item_id"])
            if not preview:
                for item in result.items:
                    db.execute("INSERT INTO inventory VALUES (?,?,?) "
                               "ON CONFLICT(character_id,item_id) DO UPDATE "
                               "SET quantity=inventory.quantity+excluded.quantity",
                               (character_id, item["item_id"], item["quantity"]))
            # Previews are recorded for reproducibility but never mutate inventory.
            db.execute("INSERT INTO loot_rolls(request_id,character_id,request_json,result_json) VALUES (?,?,?,?)",
                       (request_id, character_id, request, json.dumps(asdict(result))))
            return result
