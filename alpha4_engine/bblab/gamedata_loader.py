"""Zero-dependency loader that reads Blades & Blasters game-data/*.ts directly.

Works on any machine with no hardcoded local filesystem layout.

Discovery priority:
1. BB_GAMEDATA_DIR environment variable (optional local dev override)
2. Local GitHub cache (alpha4_engine/data/gamedata_cache.json, gitignored)
3. Bundled offline snapshot (alpha4_engine/data/gamedata_snapshot.json)

Remote source:
    https://raw.githubusercontent.com/blades-and-blasters/blades-and-blasters.github.io/main/client/src/lib/game-data
    (override with BB_GAMEDATA_URL)

Run `python alpha4_engine/sync_gamedata.py` (or use the GUI's Sync GitHub button /
automatic background check) to pull the latest data directly from GitHub.
"""
from __future__ import annotations

import json
import os
import re
import urllib.request
from pathlib import Path
from typing import Any

PKG_DIR = Path(__file__).resolve().parent
ENGINE_DIR = PKG_DIR.parent
DATA_DIR = ENGINE_DIR / "data"
CACHE_PATH = DATA_DIR / "gamedata_cache.json"
SNAPSHOT_PATH = DATA_DIR / "gamedata_snapshot.json"

REMOTE_BASE_URL = (
    os.environ.get("BB_GAMEDATA_URL")
    or "https://raw.githubusercontent.com/blades-and-blasters/blades-and-blasters.github.io/main/client/src/lib/game-data"
).rstrip("/")

GAMEDATA_FILES = (
    "changelog.ts",
    "classes.ts",
    "talents.ts",
    "stances.ts",
    "weapons.ts",
    "armor.ts",
    "speeders.ts",
    "force-abilities.ts",
    "gadgets.ts",
    "enemies.ts",
    "rules.ts",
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


def parse_version(changelog_ts: str) -> str:
    ver_m = re.search(r'version\s*:\s*"([^"]+)"', changelog_ts)
    return ver_m.group(1) if ver_m else "unknown"


def load_from_texts(texts: dict[str, str], source: str) -> dict[str, Any]:
    """Parse a full game-data bundle from a mapping of filename -> TS source text."""
    version = parse_version(texts["changelog.ts"])
    return {
        "version": version,
        "source": source,
        "classes": {
            "classes": parse_export(texts["classes.ts"], "classes"),
            "talentTrees": parse_export(texts["talents.ts"], "talentTrees"),
            "fightingStyles": parse_export(texts["stances.ts"], "fightingStyles"),
            "lightsaberStances": parse_export(texts["stances.ts"], "lightsaberStances"),
        },
        "equipment": {
            "weapons": parse_export(texts["weapons.ts"], "weapons"),
            "armors": parse_export(texts["armor.ts"], "armors"),
            "weaponModifications": parse_export(texts["weapons.ts"], "weaponModifications"),
            "armorModifications": parse_export(texts["armor.ts"], "armorModifications"),
            "speeders": parse_export(texts["speeders.ts"], "speeders"),
            "speederModules": parse_export(texts["speeders.ts"], "speederModules"),
            "forceAbilities": parse_export(texts["force-abilities.ts"], "forceAbilities"),
            "gadgets": parse_export(texts["gadgets.ts"], "gadgets"),
        },
        "enemies": parse_export(texts["enemies.ts"], "enemies"),
        "rules": {
            "version": version,
            "conditions": parse_export(texts["rules.ts"], "conditions"),
            "coreRules": parse_export(texts["rules.ts"], "coreRules"),
            "suppliesSystem": parse_export(texts["rules.ts"], "suppliesSystem"),
        },
    }


def _resolve_gamedata_dir(explicit: Path | str | None = None) -> Path | None:
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit))
    env_dir = os.environ.get("BB_GAMEDATA_DIR")
    if env_dir:
        candidates.append(Path(env_dir))
    for raw in candidates:
        p = raw.expanduser()
        if (p / "enemies.ts").is_file() and (p / "rules.ts").is_file():
            return p.resolve()
        sub = p / "client" / "src" / "lib" / "game-data"
        if (sub / "enemies.ts").is_file() and (sub / "rules.ts").is_file():
            return sub.resolve()
    return None


def load_from_dir(gd_dir: Path) -> dict[str, Any]:
    """Read the full live Blades & Blasters dataset from a local game-data/*.ts directory."""
    texts = {name: (gd_dir / name).read_text(encoding="utf-8") for name in GAMEDATA_FILES}
    return load_from_texts(texts, f"local:{gd_dir}")


def _github_parts(base_url: str = REMOTE_BASE_URL) -> tuple[str, str, str, str] | None:
    """Parse (owner, repo, ref, subdir) from a raw.githubusercontent.com URL."""
    m = re.match(
        r"^https://raw\.githubusercontent\.com/([^/]+)/([^/]+)/([^/]+)/(.+?)/?$",
        base_url.rstrip("/"),
    )
    if not m:
        return None
    return m.group(1), m.group(2), m.group(3), m.group(4)


def _http_get_text(url: str, timeout: int = 12, headers: dict[str, str] | None = None) -> str:
    hdrs = {"User-Agent": "BBCombatLab/1.0"}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, headers=hdrs)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8")


def fetch_remote_sha(base_url: str = REMOTE_BASE_URL, timeout: int = 4) -> str | None:
    """Fetch the latest commit SHA for the configured GitHub branch (40-byte response)."""
    parts = _github_parts(base_url)
    if not parts:
        return None
    owner, repo, ref, _subdir = parts
    api_url = f"https://api.github.com/repos/{owner}/{repo}/commits/{ref}"
    sha = _http_get_text(api_url, timeout=timeout, headers={"Accept": "application/vnd.github.sha"}).strip()
    return sha if re.fullmatch(r"[0-9a-f]{40}", sha) else None


def fetch_remote_version(base_url: str = REMOTE_BASE_URL, timeout: int = 6) -> str:
    """Fetch only changelog.ts from GitHub to check the current remote version."""
    cl_text = _http_get_text(f"{base_url.rstrip('/')}/changelog.ts", timeout=timeout)
    return parse_version(cl_text)


def fetch_from_github(base_url: str = REMOTE_BASE_URL, timeout: int = 12, ref_sha: str | None = None) -> dict[str, Any]:
    """Download and parse all game-data/*.ts files directly from GitHub.

    When ref_sha is known, fetches from that exact commit URL to bypass GitHub's
    ~5-minute raw CDN cache on branch URLs.
    """
    root = base_url.rstrip("/")
    parts = _github_parts(root)
    if ref_sha and parts:
        owner, repo, _ref, subdir = parts
        fetch_root = f"https://raw.githubusercontent.com/{owner}/{repo}/{ref_sha}/{subdir}"
    else:
        fetch_root = root
    texts = {name: _http_get_text(f"{fetch_root}/{name}", timeout=timeout) for name in GAMEDATA_FILES}
    bundle = load_from_texts(texts, f"github:{root}")
    if ref_sha:
        bundle["remote_sha"] = ref_sha
    return bundle


def _write_bundle(bundle: dict[str, Any], dest: Path) -> None:
    payload = {k: v for k, v in bundle.items() if k != "source"}
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def sync_from_github(
    base_url: str = REMOTE_BASE_URL,
    dest: Path = CACHE_PATH,
    write_committed_snapshot: bool = False,
    timeout: int = 12,
    ref_sha: str | None = None,
) -> dict[str, Any]:
    """Pull directly from GitHub and write local cache (and optionally bundled snapshot)."""
    if ref_sha is None:
        try:
            ref_sha = fetch_remote_sha(base_url=base_url, timeout=min(timeout, 5))
        except Exception:
            ref_sha = None
    bundle = fetch_from_github(base_url=base_url, timeout=timeout, ref_sha=ref_sha)
    _write_bundle(bundle, dest)
    if write_committed_snapshot:
        _write_bundle(bundle, SNAPSHOT_PATH)
    return bundle


def auto_refresh_cache(base_url: str = REMOTE_BASE_URL, timeout: int = 4) -> bool:
    """Check GitHub commit SHA before startup and refresh cache immediately if newer.

    Returns True if a newer commit was pulled into CACHE_PATH; silently returns False
    when offline, rate-limited, or overridden by BB_GAMEDATA_DIR.
    """
    if _resolve_gamedata_dir() is not None or os.environ.get("BB_NO_AUTO_SYNC"):
        return False
    try:
        remote_sha = fetch_remote_sha(base_url=base_url, timeout=timeout)
    except Exception:
        return False
    if not remote_sha:
        return False
    cached_sha = None
    if CACHE_PATH.is_file():
        try:
            cached_sha = json.loads(CACHE_PATH.read_text(encoding="utf-8")).get("remote_sha")
        except Exception:
            cached_sha = None
    if cached_sha == remote_sha:
        return False
    try:
        sync_from_github(base_url=base_url, timeout=12, ref_sha=remote_sha)
        return True
    except Exception:
        return False


def write_snapshot(dest: Path = SNAPSHOT_PATH, gd_dir: Path | str | None = None) -> dict[str, Any]:
    resolved = _resolve_gamedata_dir(gd_dir)
    if resolved is None:
        raise FileNotFoundError("No local game-data directory specified or found via BB_GAMEDATA_DIR.")
    bundle = load_from_dir(resolved)
    _write_bundle(bundle, dest)
    return bundle


def _load_bundle() -> dict[str, Any]:
    gd_dir = _resolve_gamedata_dir()
    if gd_dir is not None:
        return load_from_dir(gd_dir)
    if CACHE_PATH.is_file():
        data = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
        data["source"] = f"github-cache:{CACHE_PATH.name}"
        return data
    if SNAPSHOT_PATH.is_file():
        data = json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))
        data["source"] = f"snapshot:{SNAPSHOT_PATH.name}"
        return data
    raise FileNotFoundError(
        "Could not locate Blades & Blasters game data. Run `python alpha4_engine/sync_gamedata.py` "
        "to pull from GitHub or set BB_GAMEDATA_DIR."
    )


def reload_bundle() -> dict[str, Any]:
    """Reload module-level dataset globals from disk (used after auto_refresh_cache)."""
    global BUNDLE, VERSION, REMOTE_SHA, SOURCE, CLASSES, EQUIPMENT, ENEMIES, RULES, WEAPON_MODS, ARMOR_MODS
    BUNDLE = _load_bundle()
    VERSION = BUNDLE["version"]
    REMOTE_SHA = BUNDLE.get("remote_sha")
    SOURCE = BUNDLE["source"]
    CLASSES = BUNDLE["classes"]
    EQUIPMENT = BUNDLE["equipment"]
    ENEMIES = BUNDLE["enemies"]
    RULES = BUNDLE["rules"]
    WEAPON_MODS = {x["id"]: x for x in EQUIPMENT["weaponModifications"]}
    ARMOR_MODS = {x["id"]: x for x in EQUIPMENT["armorModifications"]}
    return BUNDLE


# Module-level loaded dataset (portable across all machines; no hardcoded local repo path).
BUNDLE: dict[str, Any] = _load_bundle()
VERSION: str = BUNDLE["version"]
REMOTE_SHA: str | None = BUNDLE.get("remote_sha")
SOURCE: str = BUNDLE["source"]
CLASSES: dict[str, Any] = BUNDLE["classes"]
EQUIPMENT: dict[str, Any] = BUNDLE["equipment"]
ENEMIES: list[dict[str, Any]] = BUNDLE["enemies"]
RULES: dict[str, Any] = BUNDLE["rules"]
WEAPON_MODS: dict[str, dict[str, Any]] = {x["id"]: x for x in EQUIPMENT["weaponModifications"]}
ARMOR_MODS: dict[str, dict[str, Any]] = {x["id"]: x for x in EQUIPMENT["armorModifications"]}
