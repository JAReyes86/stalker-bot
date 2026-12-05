"""Package public StalkerWeb assets. No dependencies; run from any directory."""
import json
from pathlib import Path, PurePosixPath
import re
import shutil
from build_offline import build_offline

WEB = Path(__file__).resolve().parent
OUT = WEB.parent / "dist"
OUT.mkdir(exist_ok=True)
build_offline()
for name in ("index.html", "styles.css", "bootstrap.js", "offline-app.js", "loot.js", "loot-fallback.js",
             "item-viewer.js", "app.js", "pda-audio.js", "pda-feedback.js", "engine.js", "sample-data.js"):
    shutil.copyfile(WEB / name, OUT / name)
(OUT / "data").mkdir(exist_ok=True)
files = []
# Remove obsolete feed data from an earlier package.
(OUT / "data" / "pda_chatter.json").unlink(missing_ok=True)
# Explicit allowlist: never publish SQLite files, bot state, or arbitrary data/ files.
for name in ("loot_tables.json", "items.json", "npc_names.json", "item_icons.json"):
    source = WEB / "data" / name
    if not source.exists() and name != "item_icons.json":
        source = WEB.parent / "data" / name
    destination = OUT / "data" / name
    if source.exists():
        json.loads(source.read_text(encoding="utf-8"))
        shutil.copyfile(source, destination)
        files.append(name)
    elif destination.exists():
        destination.unlink()
if "item_icons.json" in files:
    icons = json.loads((WEB / "data/item_icons.json").read_text(encoding="utf-8"))
    for value in sorted(set(icons.values())):
        path = PurePosixPath(value)
        if not re.fullmatch(r"assets/items/(?:[\w .-]+/)*[\w .-]+\.(png|webp)", value, re.I) or ".." in path.parts:
            raise ValueError(f"Invalid item icon path: {value!r}")
        source = (WEB / path).resolve()
        if not source.is_relative_to(WEB / "assets/items"):
            raise ValueError(f"Item icon is outside docs/assets/items: {value!r}")
        destination = OUT / path
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)
(OUT / "data-manifest.json").write_text(json.dumps({"mode": "bundled", "files": files}), encoding="utf-8")
print(f"StalkerWeb ready: {OUT} ({len(files)} public data files)")
