"""Build the StalkerWeb item icon mapping from local X-Ray icon packs."""
import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
import json
from pathlib import Path, PurePosixPath
import re
import sys
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "docs"
PACKS = {"maid": "Maid's Vanilla HD Icons", "data": "Data's New Junk HD Icons"}
FORMATS = {".dds", ".png", ".webp", ".tga"}
GRID = ("inv_grid_x", "inv_grid_y", "inv_grid_width", "inv_grid_height")
SECTION = re.compile(r"^!?\[([^\]]+)\]\s*(?::\s*([^\s]+(?:\s*,\s*[^\s,]+)*))?")
# Data omits icons_texture on this section. Its grid in the supplied atlas
# contains the labeled WD-40 can.
ATLAS_FALLBACKS = {("data", "nj_wd40"): "ui_icon_nj_newjunk"}


@dataclass(frozen=True)
class Icon:
    pack: str
    section: str
    texture: Path
    box: tuple | None
    names: tuple = ()

    @property
    def reference(self):
        return f"{self.pack}:{self.section}"


def normalized(value):
    value = re.sub(r"^(itm|nj)[_ -]", "", value.casefold())
    return re.sub(r"[^a-z0-9]", "", value)


def read_ltx(path):
    sections = {}
    current = None
    for line in path.read_text(encoding="cp1251", errors="replace").splitlines():
        line = line.partition(";")[0].strip()
        if match := SECTION.match(line):
            name, parents = match.groups()
            current = sections.setdefault(name.casefold(), ([], {}))
            if parents:
                current[0].extend(re.split(r"\s*,\s*", parents.casefold()))
        elif current is not None and "=" in line:
            key, value = line.split("=", 1)
            current[1][key.strip().casefold()] = value.strip().strip('"')
    return sections


def inherited(sections, name, visiting=frozenset()):
    if name in visiting or name not in sections:
        return {}
    parents, values = sections[name]
    result = {}
    for parent in parents:
        result.update(inherited(sections, parent, visiting | {name}))
    result.update(values)
    return result


def read_xml(path):
    """Read English string tables and XML item grids with attributes or child values."""
    root = ET.parse(path).getroot()
    labels = {}
    if {part.lower() for part in path.parts} & {"eng", "en", "english"}:
        labels = {entry.attrib["id"]: entry.findtext("text", "").strip()
                  for entry in root.iter("string") if "id" in entry.attrib}
    grids = {}
    defaults = {key: value for key, value in root.attrib.items() if key not in GRID}
    for entry in root.iter():
        values = dict(entry.attrib)
        values.update({child.tag: child.text.strip() for child in entry if child.text and child.text.strip()})
        name = values.get("id") or values.get("section") or values.get("name")
        if name and all(key in values for key in GRID):
            grids[name.casefold()] = ([], defaults | values)
    return labels, grids


def texture_key(value):
    return PurePosixPath(value.replace("\\", "/")).stem.casefold()


def grid_box(values):
    # Both atlases use 50 px inventory units. inv_grid_scale changes the
    # in-game display scale, so a 2x2 Data icon occupies 100x100 atlas pixels.
    cell = values.get("inv_grid_cell_size", values.get("cell_size", 50))
    width = int(values.get("inv_grid_cell_width", values.get("cell_width", cell)))
    height = int(values.get("inv_grid_cell_height", values.get("cell_height", cell)))
    x, y, columns, rows = (int(values[key]) for key in GRID)
    if min(width, height, columns, rows) <= 0 or min(x, y) < 0:
        raise ValueError("invalid inventory grid")
    return x * width, y * height, (x + columns) * width, (y + rows) * height


def scan_pack(pack, folder):
    files = sorted(path for path in folder.rglob("*") if path.is_file())
    counts = Counter(path.suffix.lower() for path in files)
    textures = defaultdict(list)
    for path in files:
        if path.suffix.lower() in FORMATS:
            textures[texture_key(path.name)].append(path)

    labels, definitions = {}, []
    for path in files:
        suffix = path.suffix.lower()
        if suffix == ".ltx":
            definitions.append((path, read_ltx(path)))
        elif suffix == ".xml":
            try:
                strings, grids = read_xml(path)
            except (ET.ParseError, LookupError, ValueError) as error:
                print(f"Skipping {path.relative_to(folder)}: {error}", file=sys.stderr)
                continue
            labels.update(strings)
            definitions.append((path, grids))

    # Installers ship mutually exclusive modules. Prefer Main, then the first
    # available module with both a grid and its corresponding texture.
    definitions.sort(key=lambda entry: ("[01 A. Main]" not in entry[0].parts, entry[0]))
    common = {}
    for _, sections in definitions:
        for name, definition in sections.items():
            common.setdefault(name, definition)

    icons, atlas_keys = {}, set()
    for path, sections in definitions:
        lookup = common | sections
        relative = path.relative_to(folder)
        module = relative.parts[1] if relative.parts[0] == "dltx" else None
        for name in sections:
            values = inherited(lookup, name)
            texture = (values.get("icons_texture") or values.get("texture") or values.get("atlas")
                       or ATLAS_FALLBACKS.get((pack, name)))
            if not texture or not all(key in values for key in GRID):
                continue
            key = texture_key(texture)
            atlas_keys.add(key)
            candidates = textures.get(key, ())
            if not candidates or name in icons:
                continue
            try:
                box = grid_box(values)
            except (ValueError, OverflowError) as error:
                print(f"Skipping {pack}:{name}: {error}", file=sys.stderr)
                continue
            source = min(candidates, key=lambda file: (
                module is None or module not in file.parts,
                "[01 A. Main]" not in file.parts,
                file,
            ))
            display_names = tuple(labels.get(values.get(field), values.get(field, ""))
                                  for field in ("inv_name", "inv_name_short", "name"))
            icons[name] = Icon(pack, name, source, box, display_names)

    for key, candidates in textures.items():
        if key not in atlas_keys and key not in icons:
            standalone = [path for path in candidates
                          if "images" not in {part.lower() for part in path.relative_to(folder).parts}
                          and not key.startswith(("ui_", "preview", "banner"))]
            if len(standalone) == 1:
                icons[key] = Icon(pack, key, standalone[0], None)

    summary = ", ".join(f"{counts[suffix]} {suffix}" for suffix in sorted(FORMATS | {".ltx", ".xml"})
                        if counts[suffix])
    print(f"{folder.name}: {summary}; {len(icons)} icon definitions")
    return icons


def match_item(item, category, indexes, aliases):
    order = ("data", "maid") if category == "junk" else ("maid", "data")
    keys = {normalized(item["id"]), normalized(item["name"])}
    for pack in order:
        icons, index = indexes[pack]
        if section := aliases.get(item["id"], {}).get(pack):
            if section in icons:
                return icons[section]
        matches = set().union(*(index.get(key, ()) for key in keys))
        if len(matches) == 1:
            return icons[matches.pop()]
    return None


def export_icon(icon, output, images, image_module):
    if icon.texture not in images:
        with image_module.open(icon.texture) as image:
            images[icon.texture] = image.convert("RGBA")
    atlas = images[icon.texture]
    if icon.box and (icon.box[2] > atlas.width or icon.box[3] > atlas.height):
        raise ValueError(f"grid {icon.box} exceeds {atlas.size} in {icon.texture.name}")
    image = atlas.crop(icon.box) if icon.box else atlas
    bounds = image.getchannel("A").getbbox()
    if not bounds:
        raise ValueError("the icon is fully transparent")
    if not re.fullmatch(r"[a-z0-9_.-]+", icon.section):
        raise ValueError("unsupported characters in icon section")
    relative = f"assets/items/generated/{icon.pack}-{icon.section}.png"
    destination = output / relative
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(".tmp")
    image.crop(bounds).save(temporary, format="PNG", optimize=True)
    temporary.replace(destination)
    return relative


def resolve_override(value, indexes):
    if isinstance(value, str) and ":" in value:
        pack, section = value.split(":", 1)
        if pack in indexes and section in indexes[pack][0]:
            return indexes[pack][0][section]
    elif isinstance(value, str):
        path = PurePosixPath(value)
        if (re.fullmatch(r"assets/items/(?:[\w .-]+/)*[\w .-]+\.(png|webp)", value, re.I)
                and path.as_posix() == value and path.parts[:2] == ("assets", "items")
                and len(path.parts) >= 3 and path.parts[2] != "generated"
                and ".." not in path.parts and (WEB / value).is_file()
                and (WEB / value).resolve().is_relative_to(WEB / "assets/items")):
            return value
    raise ValueError(f"invalid or missing override {value!r}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packs-dir", type=Path, default=ROOT / "STALKER RP FILES")
    parser.add_argument("--overrides", type=Path, default=WEB / "data/item_icon_overrides.json")
    args = parser.parse_args()
    missing = [str(args.packs_dir / name) for name in PACKS.values()
               if not (args.packs_dir / name).is_dir()]
    if missing:
        parser.exit(1, "Missing icon pack(s); existing output kept:\n  " + "\n  ".join(missing) + "\n")
    try:
        from PIL import Image
    except ImportError:
        parser.exit(1, "Pillow is required to extract icons. Run python -m pip install Pillow with "
                    "the Python interpreter you use for this script. Existing output was kept.\n")

    tables = json.loads((WEB / "data/loot_tables.json").read_text(encoding="utf-8"))
    aliases = json.loads(Path(__file__).with_name("item_icon_aliases.json").read_text(encoding="utf-8"))
    try:
        overrides = json.loads(args.overrides.read_text(encoding="utf-8-sig")) if args.overrides.exists() else {}
        if not isinstance(overrides, dict):
            raise ValueError("expected a JSON object keyed by loot item ID")
    except (OSError, ValueError) as error:
        parser.exit(1, f"{args.overrides.name}: {error}. Existing output was kept.\n")
    indexes = {}
    for pack, name in PACKS.items():
        icons = scan_pack(pack, args.packs_dir / name)
        index = defaultdict(set)
        for section, icon in icons.items():
            for name in (section, *icon.names):
                if key := normalized(name):
                    index[key].add(section)
        indexes[pack] = (icons, index)

    # Validate manual references before touching generated output.
    try:
        manual = {key: resolve_override(value, indexes) for key, value in overrides.items()}
    except ValueError as error:
        parser.exit(1, f"{args.overrides.name}: {error}. Existing output was kept.\n")
    images, exported, mapping, totals, unmatched = {}, {}, {}, Counter(), []
    for category, items in tables["items"].items():
        for item in items:
            key = item["id"]
            icon = manual.get(key) or match_item(item, category, indexes, aliases)
            try:
                if isinstance(icon, Icon):
                    if icon not in exported:
                        exported[icon] = export_icon(icon, WEB, images, Image)
                    mapping[key] = exported[icon]
                elif isinstance(icon, str):
                    mapping[key] = icon
            except (OSError, ValueError, NotImplementedError) as error:
                if key in manual:
                    parser.exit(1, f"Manual assignment for {key}: {error}. Existing mapping was kept.\n")
                print(f"{key} ({icon.reference}): {error}", file=sys.stderr)
            if key in mapping:
                totals["manual" if key in manual else "automatic"] += 1
            else:
                unmatched.append(f"{category}: {key} ({item['name']})")

    if not mapping and any(tables["items"].values()):
        parser.exit(1, "No icons matched or decoded. Existing mapping was kept.\n")
    output = WEB / "data/item_icons.json"
    temporary = output.with_suffix(".tmp")
    temporary.write_text(json.dumps(dict(sorted(mapping.items())), indent=2) + "\n", encoding="utf-8")
    temporary.replace(output)
    sys.path.insert(0, str(WEB))
    from build_offline import build_offline
    build_offline()

    print(f"{len(mapping) + len(unmatched)} items: {totals['automatic']} automatic, "
          f"{totals['manual']} manual, {len(unmatched)} need assignment.")
    for entry in unmatched:
        print(f"  {entry}")


if __name__ == "__main__":
    main()
