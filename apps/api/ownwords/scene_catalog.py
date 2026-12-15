"""Learning directions are labels. Only confirmed paths become owned database rows."""

import json
from pathlib import Path

CATALOG = json.loads(Path(__file__).with_name("scene_catalog.json").read_text(encoding="utf-8"))
ALIASES = CATALOG["aliases"]
PRESETS = frozenset(CATALOG["core"] + CATALOG["extra"])
MODES = frozenset([CATALOG["auto"], "默认", "default"])


def path_label(value: str) -> str:
    """Normalize a partial user query without requiring it to be a complete path."""
    return display_path(" / ".join(part.strip() for part in value.replace("／", "/").split("/")))


def display_path(path: str) -> str:
    root, sep, rest = path.partition(" / ")
    return ALIASES.get(root, root) + sep + rest


def equivalents(path: str) -> tuple[str, ...]:
    """Canonical name first. Search both paths, never replace an existing ID."""
    canonical = display_path(path)
    root, sep, rest = canonical.partition(" / ")
    return (canonical, *(old + sep + rest for old, new in ALIASES.items() if new == root))


def is_mode(path: str) -> bool:
    return path.partition(" / ")[0].casefold() in MODES
