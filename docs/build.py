"""Package public StalkerWeb assets. No dependencies; run from any directory."""
import json
from pathlib import Path
import shutil
from build_offline import build_offline

WEB = Path(__file__).resolve().parent
OUT = WEB.parent / "dist"
OUT.mkdir(exist_ok=True)
build_offline()
for name in ("index.html", "styles.css", "bootstrap.js", "offline-app.js", "loot.js", "loot-fallback.js", "app.js", "pda-audio.js", "pda-feedback.js", "engine.js", "sample-data.js"):
    shutil.copyfile(WEB / name, OUT / name)
(OUT / "data").mkdir(exist_ok=True)
files = []
# Remove obsolete feed data from an earlier package.
(OUT / "data" / "pda_chatter.json").unlink(missing_ok=True)
# Explicit allowlist: never publish SQLite files, bot state, or arbitrary data/ files.
for name in ("loot_tables.json", "items.json", "npc_names.json"):
    source = WEB / "data" / name
    if not source.exists():
        source = WEB.parent / "data" / name
    destination = OUT / "data" / name
    if source.exists():
        json.loads(source.read_text(encoding="utf-8"))
        shutil.copyfile(source, destination)
        files.append(name)
    elif destination.exists():
        destination.unlink()
(OUT / "data-manifest.json").write_text(json.dumps({"mode": "bundled", "files": files}), encoding="utf-8")
print(f"StalkerWeb ready: {OUT} ({len(files)} public data files)")
