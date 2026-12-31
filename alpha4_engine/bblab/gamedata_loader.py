"""Zero-dependency loader that reads Blades & Blasters game-data/*.ts directly.

Discovery priority:
1. BB_GAMEDATA_DIR environment variable (repo root or .../client/src/lib/game-data)
2. Sibling local repo (../../BladesAndBlasters/SWRPG/client/src/lib/game-data)
3. Bundled offline snapshot (alpha4_engine/data/gamedata_snapshot.json)

Whenever the user pulls or edits the main Blades & Blasters repository, Combat Lab
picks up the updated stats, enemies, classes, talents, stances, weapons, armor,
modifications, gadgets, Force abilities, and rules automatically with no manual sync.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

PKG_DIR = Path(__file__).resolve().parent
ENGINE_DIR = PKG_DIR.parent
DATA_DIR = ENGINE_DIR / "data"
SNAPSHOT_PATH = DATA_DIR / "gamedata_snapshot.json"

DEFAULT_SIBLING_CANDIDATES = (
    ENGINE_DIR.parent.parent / "BladesAndBlasters" / "SWRPG" / "client" / "src" / "lib" / "game-data",
    ENGINE_DIR.parent.parent / "blades-and-blasters.github.io" / "client" / "src" / "lib" / "game-data",
)

# ---------------------------------------------------------------------------
# Minimal recursive-descent parser for TypeScript data literals
# ---------------------------------------------------------------------------
_IDENT_START = re.compile(r"[A-Za-z_$]")
_IDENT_CONT = re.compile(r"[A-Za-z0-9_$]")
_NUMBER_RE = re.compile(r"-?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?")


class _TSLiteralParser:
    def __init__(self, src: str, pos: int = 0) -> None:
        self.src = src
        self.n = len(src)
        self.pos = pos

    def _skip_ws_and_comments(self) -> None:
        s = self.src
        n = self.n
        i = self.pos
        while i < n:
            c = s[i]
            if c in " \t\r\n\ufeff":
                i += 1
            elif c == "/" and i + 1 < n and s[i + 1] == "/":
                j = s.find("\n", i + 2)
                i = n if j == -1 else j + 1
            elif c == "/" and i + 1 < n and s[i + 1] == "*":
                j = s.find("*/", i + 2)
                if j == -1:
                    raise ValueError(f"Unterminated block comment at {i}")
                i = j + 2
            else:
                break
        self.pos = i

    def parse_value(self) -> Any:
        self._skip_ws_and_comments()
        if self.pos >= self.n:
            raise ValueError("Unexpected EOF while parsing TS literal")
        c = self.src[self.pos]
        if c == "{":
            val = self._parse_object()
        elif c == "[":
            val = self._parse_array()
        elif c in ('"', "'", "`"):
            val = self._parse_string(c)
        elif c == "-" or c.isdigit():
            val = self._parse_number()
        else:
            ident = self._parse_ident()
            if ident == "true":
                val = True
            elif ident == "false":
                val = False
            elif ident in ("null", "undefined"):
                val = None
            else:
                raise ValueError(f"Unexpected identifier {ident!r} at {self.pos}")
        # Skip trailing TypeScript "as const" / "as SomeType" annotations if present.
        self._skip_ws_and_comments()
        if self.src.startswith("as ", self.pos):
            saved = self.pos
            self.pos += 3
            self._skip_ws_and_comments()
            # Consume simple type token like `const` or `Foo[]`.
            while self.pos < self.n and (self.src[self.pos].isalnum() or self.src[self.pos] in "_[]<>|&"):
                self.pos += 1
            self._skip_ws_and_comments()
            if self.pos > saved and self.pos < self.n and self.src[self.pos] not in ",]});\r\n":
                self.pos = saved
        return val

    def _parse_string(self, quote: str) -> str:
        s = self.src
        n = self.n
        i = self.pos + 1
        out: list[str] = []
        while i < n:
            c = s[i]
            if c == "\\":
                i += 1
                if i >= n:
                    raise ValueError("Unterminated escape in string")
                esc = s[i]
                mapping = {
                    "n": "\n",
                    "r": "\r",
                    "t": "\t",
                    "b": "\b",
                    "f": "\f",
                    "\\": "\\",
                    '"': '"',
                    "'": "'",
                    "`": "`",
                }
                if esc in mapping:
                    out.append(mapping[esc])
                    i += 1
                elif esc == "u" and i + 4 < n:
                    out.append(chr(int(s[i + 1 : i + 5], 16)))
                    i += 5
                elif esc == "x" and i + 2 < n:
                    out.append(chr(int(s[i + 1 : i + 3], 16)))
                    i += 3
                else:
                    out.append(esc)
                    i += 1
            elif c == quote:
                self.pos = i + 1
                return "".join(out)
            else:
                out.append(c)
                i += 1
        raise ValueError(f"Unterminated string starting at {self.pos}")

    def _parse_number(self) -> int | float:
        m = _NUMBER_RE.match(self.src, self.pos)
        if not m:
            raise ValueError(f"Invalid number at {self.pos}")
        self.pos = m.end()
        raw = m.group(0)
        return float(raw) if ("." in raw or "e" in raw or "E" in raw) else int(raw)

    def _parse_ident(self) -> str:
        s = self.src
        n = self.n
        i = self.pos
        if i >= n or not _IDENT_START.match(s[i]):
            raise ValueError(f"Expected identifier at {i}: {s[i:i+20]!r}")
        i += 1
        while i < n and _IDENT_CONT.match(s[i]):
            i += 1
        name = s[self.pos : i]
        self.pos = i
        return name

    def _parse_array(self) -> list[Any]:
        assert self.src[self.pos] == "["
        self.pos += 1
        items: list[Any] = []
        while True:
            self._skip_ws_and_comments()
            if self.pos >= self.n:
                raise ValueError("Unterminated array literal")
            if self.src[self.pos] == "]":
                self.pos += 1
                return items
            items.append(self.parse_value())
            self._skip_ws_and_comments()
            if self.pos < self.n and self.src[self.pos] == ",":
                self.pos += 1
            elif self.pos < self.n and self.src[self.pos] == "]":
                self.pos += 1
                return items
            else:
                raise ValueError(f"Expected ',' or ']' at {self.pos}: {self.src[self.pos:self.pos+30]!r}")

    def _parse_object(self) -> dict[str, Any]:
        assert self.src[self.pos] == "{"
        self.pos += 1
        obj: dict[str, Any] = {}
        while True:
            self._skip_ws_and_comments()
            if self.pos >= self.n:
                raise ValueError("Unterminated object literal")
            c = self.src[self.pos]
            if c == "}":
                self.pos += 1
                return obj
            if c in ('"', "'"):
                key = self._parse_string(c)
            else:
                key = self._parse_ident()
            self._skip_ws_and_comments()
            if self.pos >= self.n or self.src[self.pos] != ":":
                raise ValueError(f"Expected ':' after key {key!r} at {self.pos}")
            self.pos += 1
            obj[key] = self.parse_value()
            self._skip_ws_and_comments()
            if self.pos < self.n and self.src[self.pos] == ",":
                self.pos += 1
            elif self.pos < self.n and self.src[self.pos] == "}":
                self.pos += 1
                return obj
            else:
                raise ValueError(f"Expected ',' or '}}' at {self.pos}: {self.src[self.pos:self.pos+30]!r}")


def parse_export(ts_source: str, export_name: str) -> Any:
    """Extract and parse `export const <export_name>[: Type] = <literal>;` from a TS file."""
    pat = re.compile(rf"^export\s+const\s+{re.escape(export_name)}\b", re.M)
    m = pat.search(ts_source)
    if not m:
        raise KeyError(f"Export {export_name!r} not found")
    # Find the assignment '=' at bracket depth 0 (skipping type annotations like `Foo<A = B>`).
    i = m.end()
    n = len(ts_source)
    depth = 0
    while i < n:
        c = ts_source[i]
        if c in "<([{":
            depth += 1
        elif c in ">)]}":
            depth = max(0, depth - 1)
        elif c == "=" and depth == 0:
            i += 1
            break
        i += 1
    else:
        raise ValueError(f"No '=' found for export {export_name!r}")
    return _TSLiteralParser(ts_source, i).parse_value()


def _resolve_gamedata_dir(explicit: Path | str | None = None) -> Path | None:
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit))
    env_dir = os.environ.get("BB_GAMEDATA_DIR")
    if env_dir:
        candidates.append(Path(env_dir))
    candidates.extend(DEFAULT_SIBLING_CANDIDATES)

    for raw in candidates:
        p = raw.expanduser()
        if (p / "enemies.ts").is_file() and (p / "rules.ts").is_file():
            return p.resolve()
        sub = p / "client" / "src" / "lib" / "game-data"
        if (sub / "enemies.ts").is_file() and (sub / "rules.ts").is_file():
            return sub.resolve()
    return None


def load_from_dir(gd_dir: Path) -> dict[str, Any]:
    """Read the full live Blades & Blasters combat/catalogue dataset from game-data/*.ts."""
    def rd(filename: str) -> str:
        return (gd_dir / filename).read_text(encoding="utf-8")

    cl_src = rd("changelog.ts")
    ver_m = re.search(r'version\s*:\s*"([^"]+)"', cl_src)
    version = ver_m.group(1) if ver_m else "unknown"

    classes_src = rd("classes.ts")
    talents_src = rd("talents.ts")
    stances_src = rd("stances.ts")
    weapons_src = rd("weapons.ts")
    armor_src = rd("armor.ts")
    speeders_src = rd("speeders.ts")
    force_src = rd("force-abilities.ts")
    gadgets_src = rd("gadgets.ts")
    enemies_src = rd("enemies.ts")
    rules_src = rd("rules.ts")

    return {
        "version": version,
        "source": str(gd_dir),
        "classes": {
            "classes": parse_export(classes_src, "classes"),
            "talentTrees": parse_export(talents_src, "talentTrees"),
            "fightingStyles": parse_export(stances_src, "fightingStyles"),
            "lightsaberStances": parse_export(stances_src, "lightsaberStances"),
        },
        "equipment": {
            "weapons": parse_export(weapons_src, "weapons"),
            "armors": parse_export(armor_src, "armors"),
            "weaponModifications": parse_export(weapons_src, "weaponModifications"),
            "armorModifications": parse_export(armor_src, "armorModifications"),
            "speeders": parse_export(speeders_src, "speeders"),
            "speederModules": parse_export(speeders_src, "speederModules"),
            "forceAbilities": parse_export(force_src, "forceAbilities"),
            "gadgets": parse_export(gadgets_src, "gadgets"),
        },
        "enemies": parse_export(enemies_src, "enemies"),
        "rules": {
            "version": version,
            "conditions": parse_export(rules_src, "conditions"),
            "coreRules": parse_export(rules_src, "coreRules"),
            "suppliesSystem": parse_export(rules_src, "suppliesSystem"),
        },
    }


def _load_bundle() -> dict[str, Any]:
    gd_dir = _resolve_gamedata_dir()
    if gd_dir is not None:
        return load_from_dir(gd_dir)
    if SNAPSHOT_PATH.is_file():
        data = json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))
        data["source"] = f"bundled:{SNAPSHOT_PATH.name}"
        return data
    raise FileNotFoundError(
        "Could not locate Blades & Blasters game-data/*.ts or bundled gamedata_snapshot.json. "
        "Set BB_GAMEDATA_DIR to your Blades & Blasters game-data directory."
    )


def write_snapshot(dest: Path = SNAPSHOT_PATH, gd_dir: Path | str | None = None) -> dict[str, Any]:
    resolved = _resolve_gamedata_dir(gd_dir)
    if resolved is None:
        raise FileNotFoundError("No live game-data directory found to snapshot.")
    bundle = load_from_dir(resolved)
    payload = {k: v for k, v in bundle.items() if k != "source"}
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return bundle


# Module-level loaded dataset (automatically live when BladesAndBlasters repo is present).
BUNDLE: dict[str, Any] = _load_bundle()
VERSION: str = BUNDLE["version"]
SOURCE: str = BUNDLE["source"]
CLASSES: dict[str, Any] = BUNDLE["classes"]
EQUIPMENT: dict[str, Any] = BUNDLE["equipment"]
ENEMIES: list[dict[str, Any]] = BUNDLE["enemies"]
RULES: dict[str, Any] = BUNDLE["rules"]
WEAPON_MODS: dict[str, dict[str, Any]] = {x["id"]: x for x in EQUIPMENT["weaponModifications"]}
ARMOR_MODS: dict[str, dict[str, Any]] = {x["id"]: x for x in EQUIPMENT["armorModifications"]}
