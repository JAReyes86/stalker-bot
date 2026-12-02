"""
combat.py - Pure-Python S.T.A.L.K.E.R. TTRPG combat math.

No discord.py imports here, so every formula can be unit-tested on its own.

WHERE TO CUSTOMIZE
------------------
* Tunable constants / lookup tables are grouped at the top of this file.
* COVER_MODS and RANGE_MODS are HOUSE DEFAULTS: your rules document does not
  define cover/range/aim, so edit these to taste.
* The resolution pipeline lives in `resolve_attack()` and is split into
  numbered steps that mirror your rules document.
"""
from __future__ import annotations

import math
import random
import re
from dataclasses import asdict, dataclass, field
from typing import Any, Mapping, Optional, Sequence

# ---------------------------------------------------------------------------
# Tunable rules constants (Section 2: Accuracy System)
# ---------------------------------------------------------------------------
MISS_MAX = 5                 # modified roll 1-5  -> miss
GRAZE_MAX = 9                # modified roll 6-9  -> graze; 10-19 -> center mass
GRAZE_PEN_PENALTY = 10       # graze: -10 PEN, no bonus damage
HEADSHOT_PEN_BONUS = 15      # natural 20: +15 PEN
HEADSHOT_DMG_MULT = 2        # natural 20: double total damage
HP_DOUBLING_BR_THRESHOLD = 20  # HP pen penalty doubles if target BR is OVER this

# ---------------------------------------------------------------------------
# Penetration outcome table (Section 3)
# key -> (label, damage %, base durability loss)
# Delta thresholds are applied in `classify_delta()`.
# ---------------------------------------------------------------------------
OUTCOMES: dict[str, tuple[str, int, int]] = {
    "full":    ("Full Penetration", 100, 5),
    "partial": ("Partial Penetration / Spalling", 50, 2),
    "deflect": ("Deflection / Blunt Trauma", 15, 1),
    "none":    ("No Effect / Ricochet", 0, 0),
}
PARTIAL_MIN_DELTA = -15
DEFLECT_MIN_DELTA = -30

# ---------------------------------------------------------------------------
# Armor degradation (Section 5): (durability % must be ABOVE, BR multiplier %)
# ---------------------------------------------------------------------------
DEGRADATION_STEPS: tuple[tuple[int, int], ...] = ((75, 100), (50, 85), (25, 70), (0, 55))

# ---------------------------------------------------------------------------
# HOUSE-RULE situational modifiers (CUSTOMIZE ME)
#   COVER_MODS : modifier to the d20 accuracy roll
#   RANGE_MODS : (accuracy modifier, PEN modifier)
# ---------------------------------------------------------------------------
COVER_MODS: dict[str, int] = {"none": 0, "partial": -2, "heavy": -4}
RANGE_MODS: dict[str, tuple[int, int]] = {
    "point_blank": (2, 0),
    "close": (0, 0),
    "medium": (-1, -3),
    "long": (-3, -6),
    "extreme": (-5, -10),
}

HIT_LABELS = {
    "miss": "Miss",
    "graze": "Graze (glancing hit)",
    "center": "Center Mass",
    "headshot": "HEADSHOT (Natural 20)",
}


# ---------------------------------------------------------------------------
# Dice
# ---------------------------------------------------------------------------
_DICE_RE = re.compile(r"^\s*(\d*)d(\d+)\s*([+-]\s*\d+)?\s*$", re.IGNORECASE)


def roll_dice(expr: Any, rng: Any = random) -> tuple[int, str]:
    """Roll '2d6+3', 'd8', or a flat number ('30' / 30). Returns (total, detail)."""
    if isinstance(expr, (int, float)):
        return int(expr), str(int(expr))
    text = str(expr).strip()
    if re.fullmatch(r"[+-]?\d+", text):
        return int(text), text
    m = _DICE_RE.match(text)
    if not m:
        raise ValueError(f"Invalid dice expression: {expr!r}")
    count = int(m.group(1) or 1)
    sides = int(m.group(2))
    mod = int(m.group(3).replace(" ", "")) if m.group(3) else 0
    rolls = [rng.randint(1, sides) for _ in range(count)]
    total = sum(rolls) + mod
    detail = f"[{', '.join(map(str, rolls))}]" + (f"{mod:+d}" if mod else "")
    return total, detail


# ---------------------------------------------------------------------------
# Small pure formulas
# ---------------------------------------------------------------------------
def br_multiplier_pct(durability: int, max_durability: int) -> int:
    """Durability -> Effective BR multiplier (%), per Section 5."""
    if durability <= 0:
        return 0
    for floor_pct, mult in DEGRADATION_STEPS:
        # integer cross-multiplication avoids float edge cases
        if durability * 100 > floor_pct * max_durability:
            return mult
    return DEGRADATION_STEPS[-1][1]


def effective_br(base_br: int, durability: int, max_durability: int) -> int:
    """Total BR after degradation, rounded down."""
    return base_br * br_multiplier_pct(durability, max_durability) // 100


def classify_accuracy(natural: int, modified: int) -> str:
    """
    Natural 1 always misses, natural 20 is always a headshot (modifiers can't
    create or remove a headshot). Otherwise the MODIFIED roll picks the band,
    capped at center mass.
    """
    if natural == 1:
        return "miss"
    if natural == 20:
        return "headshot"
    if modified <= MISS_MAX:
        return "miss"
    if modified <= GRAZE_MAX:
        return "graze"
    return "center"


def classify_delta(delta: int) -> str:
    """Penetration Delta (PEN - BR) -> outcome key."""
    if delta >= 0:
        return "full"
    if delta >= PARTIAL_MIN_DELTA:
        return "partial"
    if delta >= DEFLECT_MIN_DELTA:
        return "deflect"
    return "none"


# ---------------------------------------------------------------------------
# Result container
# ---------------------------------------------------------------------------
@dataclass
class AttackResult:
    """Every intermediate number, so GMs/players can verify the math."""
    # Roll
    natural_roll: int = 0
    aim_bonus: int = 0
    cover_mod: int = 0
    range_acc_mod: int = 0
    modified_roll: int = 0
    hit_type: str = "miss"
    # Damage
    base_damage_roll: int = 0
    base_damage_detail: str = ""
    ammo_dmg_mult: float = 1.0
    base_damage_after_mult: int = 0
    bonus_damage_roll: int = 0
    bonus_damage_detail: str = ""
    damage_multiplier: int = 1          # x2 on headshot
    raw_damage: int = 0                 # before armor
    # Penetration
    pen_breakdown: list[tuple[str, int]] = field(default_factory=list)
    effective_pen: int = 0
    # Armor
    suit_br: int = 0
    plate_br: int = 0
    total_base_br: int = 0
    durability_before: int = 0
    max_durability: int = 0
    br_multiplier_pct: int = 100
    effective_br: int = 0
    # Resolution
    delta: Optional[int] = None
    outcome: str = "miss"               # miss | full | partial | deflect | none
    outcome_label: str = "Miss"
    damage_pct: int = 0
    damage_dealt: int = 0
    durability_loss: int = 0
    durability_after: int = 0
    br_multiplier_pct_after: int = 100
    effective_br_after: int = 0
    plate_shattered: bool = False
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# ---------------------------------------------------------------------------
# Main resolver
# ---------------------------------------------------------------------------
def resolve_attack(
    weapon: Mapping[str, Any],
    ammo: Mapping[str, Any],
    armor: Mapping[str, Any],
    *,
    plates: Sequence[Mapping[str, Any]] = (),
    durability: Optional[int] = None,
    cover: str = "none",
    distance: str = "close",
    aim_bonus: int = 0,
    rng: Any = random,
    forced_roll: Optional[int] = None,
) -> AttackResult:
    """
    Resolve one shot. Pass `rng=random.Random(seed)` or `forced_roll=N` for tests.

    Pipeline (mirrors the rules doc):
      0. Armor state   -> Effective BR (suit + plates, then durability degradation)
      1. Accuracy      -> miss / graze / center mass / headshot
      2. Damage        -> ammo damage x multiplier, + weapon bonus dice, x2 on headshot
      3. Penetration   -> ammo PEN + modifiers (+ graze/headshot adjustments)
      4. Delta         -> PEN - BR picks an outcome row (damage %, durability loss)
      5. Plate effects -> steel/ceramic/kevlar adjustments
    """
    r = AttackResult()

    # --- 0. Armor state ----------------------------------------------------
    r.max_durability = int(armor["max_durability"])
    r.durability_before = (
        r.max_durability if durability is None
        else max(0, min(int(durability), r.max_durability))
    )
    r.suit_br = int(armor["br"])
    r.plate_br = sum(int(p.get("br", 0)) for p in plates)
    r.total_base_br = r.suit_br + r.plate_br
    r.br_multiplier_pct = br_multiplier_pct(r.durability_before, r.max_durability)
    r.effective_br = r.total_base_br * r.br_multiplier_pct // 100
    r.durability_after = r.durability_before
    r.br_multiplier_pct_after = r.br_multiplier_pct
    r.effective_br_after = r.effective_br

    # --- 1. Accuracy -------------------------------------------------------
    r.natural_roll = forced_roll if forced_roll is not None else rng.randint(1, 20)
    r.aim_bonus = aim_bonus
    r.cover_mod = COVER_MODS[cover]
    r.range_acc_mod, range_pen = RANGE_MODS[distance]
    r.modified_roll = r.natural_roll + r.aim_bonus + r.cover_mod + r.range_acc_mod
    r.hit_type = classify_accuracy(r.natural_roll, r.modified_roll)

    if r.hit_type == "miss":
        r.outcome, r.outcome_label = "miss", "Miss"
        r.notes.append("Complete whiff: no damage, no armor wear.")
        return r

    # --- 2. Damage ---------------------------------------------------------
    r.base_damage_roll, r.base_damage_detail = roll_dice(ammo["damage"], rng)
    r.ammo_dmg_mult = float(ammo.get("dmg_mult", 1.0))
    r.base_damage_after_mult = math.floor(r.base_damage_roll * r.ammo_dmg_mult + 1e-9)

    if r.hit_type == "graze":
        r.bonus_damage_roll, r.bonus_damage_detail = 0, "skipped (graze)"
    else:
        r.bonus_damage_roll, r.bonus_damage_detail = roll_dice(weapon.get("bonus_damage", 0), rng)

    r.damage_multiplier = HEADSHOT_DMG_MULT if r.hit_type == "headshot" else 1
    r.raw_damage = (r.base_damage_after_mult + r.bonus_damage_roll) * r.damage_multiplier

    # --- 3. Penetration ----------------------------------------------------
    pen_mod = int(ammo.get("pen_mod", 0))
    if ammo.get("hp_doubling") and r.effective_br > HP_DOUBLING_BR_THRESHOLD:
        pen_mod *= 2
        r.notes.append(f"HP penalty doubled (target BR over {HP_DOUBLING_BR_THRESHOLD}).")
    r.pen_breakdown.append((f"{ammo['name']} base PEN", int(ammo["pen"])))
    if pen_mod:
        r.pen_breakdown.append((f"{ammo.get('type', 'Ammo')} modifier", pen_mod))
    if weapon.get("pen_mod"):
        r.pen_breakdown.append(("Weapon modifier", int(weapon["pen_mod"])))
    if range_pen:
        r.pen_breakdown.append((f"Range ({distance.replace('_', ' ')})", range_pen))
    if r.hit_type == "graze":
        r.pen_breakdown.append(("Graze (steep angle)", -GRAZE_PEN_PENALTY))
    if r.hit_type == "headshot":
        r.pen_breakdown.append(("Headshot bypass", HEADSHOT_PEN_BONUS))
    r.effective_pen = max(0, sum(v for _, v in r.pen_breakdown))  # PEN floor is 0

    # --- 4. Delta & outcome ------------------------------------------------
    r.delta = r.effective_pen - r.effective_br
    r.outcome = classify_delta(r.delta)
    r.outcome_label, r.damage_pct, base_loss = OUTCOMES[r.outcome]

    # --- 5. Damage + durability, with plate effects ------------------------
    if r.outcome == "full":
        r.damage_dealt = r.raw_damage
    elif r.outcome == "partial":
        # Kevlar liner lowers this from 50% to 25%
        r.damage_pct = min([r.damage_pct] + [int(p["partial_damage_pct"])
                           for p in plates if "partial_damage_pct" in p])
        r.damage_dealt = r.raw_damage * r.damage_pct // 100   # rounded down
    elif r.outcome == "deflect":
        r.damage_dealt = max(1, r.raw_damage * r.damage_pct // 100)  # min 1 blunt
    else:
        r.damage_dealt = 0

    if r.outcome == "none":
        # Ceramic still loses 1 on a ricochet
        r.durability_loss = max([int(p.get("no_effect_durability_loss", 0)) for p in plates] + [0])
    else:
        if r.outcome == "partial":
            base_loss = max(0, base_loss - sum(int(p.get("partial_durability_reduction", 0)) for p in plates))
        mult = max([int(p.get("durability_multiplier", 1)) for p in plates] + [1])
        r.durability_loss = base_loss * mult

    r.durability_after = max(0, r.durability_before - r.durability_loss)
    r.br_multiplier_pct_after = br_multiplier_pct(r.durability_after, r.max_durability)
    r.effective_br_after = r.total_base_br * r.br_multiplier_pct_after // 100

    if r.durability_after == 0 and r.durability_before > 0:
        if any(p.get("shatters_at_zero") for p in plates):
            r.plate_shattered = True
            r.notes.append("Ceramic plate shatters permanently!")
        r.notes.append("Outfit destroyed (0 Durability).")
    return r
