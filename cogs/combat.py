"""
Combat cog: /attack and /checkitem.

All math lives in the top-level combat.py module; this file only handles
Discord I/O (autocomplete, validation, embeds).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping, Optional

import discord
from discord import app_commands
from discord.ext import commands

import combat as engine  # top-level combat.py (pure math)
import pda

ITEMS_PATH = Path(__file__).resolve().parent.parent / "data" / "items.json"
CATEGORIES = ("weapons", "ammo", "armor", "plates")

COVER_CHOICES = [app_commands.Choice(name=k.title(), value=k) for k in engine.COVER_MODS]
RANGE_CHOICES = [app_commands.Choice(name=k.replace("_", " ").title(), value=k) for k in engine.RANGE_MODS]

def load_items() -> dict[str, dict[str, Any]]:
    data = json.loads(ITEMS_PATH.read_text(encoding="utf-8"))
    return {cat: data.get(cat, {}) for cat in CATEGORIES}


def _suggest(items: Mapping[str, Mapping[str, Any]], current: str,
             keep=lambda k, v: True) -> list[app_commands.Choice[str]]:
    cur = current.lower()
    out = []
    for key, val in items.items():
        if keep(key, val) and (cur in val["name"].lower() or cur in key.lower()):
            out.append(app_commands.Choice(name=val["name"][:100], value=key))
        if len(out) == 25:  # Discord's autocomplete cap
            break
    return out


def _signed(n: int) -> str:
    return f"{n:+d}"


def build_attack_embed(r: engine.AttackResult, weapon: Mapping, ammo: Mapping, armor: Mapping,
                       plates: list[Mapping]) -> discord.Embed:
    target = armor["name"] + (" + " + ", ".join(p["name"] for p in plates) if plates else "")
    e = pda.embed("COMBAT", pda.line("Weapon", weapon['name']) + "\n" + pda.line("Ammo", ammo['name']) +
                  "\n" + pda.line("Target", target), status=r.outcome_label)

    mods = [f"aim {_signed(r.aim_bonus)}"] if r.aim_bonus else []
    if r.cover_mod:
        mods.append(f"cover {_signed(r.cover_mod)}")
    if r.range_acc_mod:
        mods.append(f"range {_signed(r.range_acc_mod)}")
    e.add_field(
        name="🎲 Accuracy",
        value=f"d20 = `{r.natural_roll}`" + (f" ({', '.join(mods)}) → `{r.modified_roll}`" if mods else "")
              + f"\n{pda.value(engine.HIT_LABELS[r.hit_type])}",
        inline=False)

    if r.hit_type == "miss":
        e.description += "\n> No damage. No armor wear."
        return e

    dmg = f"Ammo: `{r.base_damage_detail}`"
    if r.ammo_dmg_mult != 1.0:
        dmg += f" ×{r.ammo_dmg_mult:g} = `{r.base_damage_after_mult}`"
    dmg += f"\nBonus: `{r.bonus_damage_detail}`" + (f" = `{r.bonus_damage_roll}`" if r.hit_type != "graze" else "")
    if r.damage_multiplier > 1:
        dmg += f"\nHeadshot ×{r.damage_multiplier}"
    dmg += f"\nRaw damage: `{r.raw_damage}`"
    e.add_field(name="💥 Damage Roll", value=dmg, inline=True)

    pen = "\n".join(f"{label}: `{_signed(v)}`" if i else f"{label}: `{v}`"
                    for i, (label, v) in enumerate(r.pen_breakdown))
    e.add_field(name="🛡️ PEN vs BR", value=(
        f"{pen}\n**Effective PEN:** `{r.effective_pen}`\n\n"
        f"BR: {r.suit_br} + plates {r.plate_br} = {r.total_base_br}\n"
        f"Durability {r.durability_before}/{r.max_durability} → ×{r.br_multiplier_pct}%\n"
        f"**Effective BR:** `{r.effective_br}`"), inline=True)

    e.add_field(name="📐 Result", value=(
        f"Delta: `{r.effective_pen} − {r.effective_br} = {r.delta}`\n"
        f"{pda.value(r.outcome_label)} (`{r.damage_pct}%` damage)\n"
        f"Target takes `{r.damage_dealt}` damage"
        + (" (blunt)" if r.outcome == "deflect" else "")), inline=False)

    cond = f"Durability: `{r.durability_before} → {r.durability_after} / {r.max_durability}` (−{r.durability_loss})"
    if r.effective_br_after != r.effective_br:
        cond += f"\nEffective BR drops: {r.effective_br} → **{r.effective_br_after}**"
    e.add_field(name="🔧 Armor Condition", value=cond, inline=False)
    if r.notes:
        e.add_field(name="Status", value="\n".join("> " + pda.text(note) for note in r.notes)[:1024], inline=False)
    return e


class CombatCog(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.items = load_items()

    async def cog_app_command_error(self, interaction, error):
        await pda.command_error(interaction, error)

    # -- /attack -------------------------------------------------------------
    @app_commands.command(name="attack", description="Resolve a shot: accuracy, penetration, damage, armor wear.")
    @app_commands.describe(
        weapon="Attacker's weapon", ammo="Ammo loaded (filtered to the weapon's caliber)",
        armor="Target's armor suit", cover="Target's cover (house rule)", distance="Range band (house rule)",
        aim="Aim bonus to the d20 roll (0-5)",
        durability="Armor's CURRENT durability (default: full)",
        plate="Inserted ballistic plate", liner="Kevlar liner installed")
    @app_commands.choices(cover=COVER_CHOICES, distance=RANGE_CHOICES)
    @app_commands.rename(distance="range")
    async def attack(self, interaction: discord.Interaction, weapon: str, ammo: str, armor: str,
                     cover: str = "none", distance: str = "close",
                     aim: app_commands.Range[int, 0, 5] = 0,
                     durability: Optional[app_commands.Range[int, 0, 500]] = None,
                     plate: Optional[str] = None, liner: bool = False, public: Optional[bool] = None) -> None:
        w = self.items["weapons"].get(weapon)
        a = self.items["ammo"].get(ammo)
        s = self.items["armor"].get(armor)
        if not (w and a and s):
            await pda.send(interaction, pda.embed("COMBAT", status=
                "Unknown weapon, ammo, or armor. Use the autocomplete suggestions."), public=public)
            return
        if w["caliber"] != a["caliber"]:
            await pda.send(interaction, pda.embed("COMBAT", status=
                f"{w['name']} fires {w['caliber']}, but {a['name']} is {a['caliber']}."), public=public)
            return
        plates = []
        if plate:
            p = self.items["plates"].get(plate)
            if not p or p.get("liner"):
                await pda.send(interaction, pda.embed("COMBAT", status="Unknown plate."), public=public)
                return
            plates.append(p)
        if liner and "kevlar_liner" in self.items["plates"]:
            plates.append(self.items["plates"]["kevlar_liner"])

        result = engine.resolve_attack(w, a, s, plates=plates, durability=durability,
                                       cover=cover, distance=distance, aim_bonus=aim)
        await pda.send(interaction, build_attack_embed(result, w, a, s, plates), public=public)

    @attack.autocomplete("weapon")
    async def _weapon_ac(self, interaction: discord.Interaction, current: str):
        return _suggest(self.items["weapons"], current)

    @attack.autocomplete("ammo")
    async def _ammo_ac(self, interaction: discord.Interaction, current: str):
        w = self.items["weapons"].get(getattr(interaction.namespace, "weapon", None) or "")
        cal = w["caliber"] if w else None
        return _suggest(self.items["ammo"], current, lambda k, v: cal is None or v["caliber"] == cal)

    @attack.autocomplete("armor")
    async def _armor_ac(self, interaction: discord.Interaction, current: str):
        return _suggest(self.items["armor"], current)

    @attack.autocomplete("plate")
    async def _plate_ac(self, interaction: discord.Interaction, current: str):
        return _suggest(self.items["plates"], current, lambda k, v: not v.get("liner"))

    # -- /checkitem ----------------------------------------------------------
    @app_commands.command(name="checkitem", description="Look up a weapon, ammo type, armor suit, or plate.")
    @app_commands.describe(item="Item to look up")
    async def checkitem(self, interaction: discord.Interaction, item: str, public: Optional[bool] = None) -> None:
        cat, _, key = item.partition(":")
        data = self.items.get(cat, {}).get(key)
        if not data:
            await pda.send(interaction, pda.embed("ITEM DATABASE", status="Item not found. Use the autocomplete."), public=public)
            return
        e = pda.embed("ITEM DATABASE", pda.line("Item", data["name"]) + "\n" + pda.line("Category", cat),
                      status=data.get("description") or "Item record retrieved.")
        skip = {"name", "description"}
        for k, v in data.items():
            if k not in skip:
                e.add_field(name=k.replace("_", " ").title(), value=pda.value(v), inline=True)
        await pda.send(interaction, e, public=public)

    @checkitem.autocomplete("item")
    async def _item_ac(self, interaction: discord.Interaction, current: str):
        cur = current.lower()
        out = []
        for cat in CATEGORIES:
            for key, val in self.items[cat].items():
                if cur in val["name"].lower() or cur in key.lower():
                    label = f"{val['name']} ({cat.rstrip('s') if cat != 'armor' else 'armor'})"
                    out.append(app_commands.Choice(name=label[:100], value=f"{cat}:{key}"))
        return out[:25]


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(CombatCog(bot))
