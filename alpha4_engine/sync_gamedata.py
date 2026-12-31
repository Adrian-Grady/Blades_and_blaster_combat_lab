"""Pull the latest Blades & Blasters game-data/*.ts directly from GitHub (or a local folder).

Usage:
    python sync_gamedata.py                 # fetch from GitHub -> data/gamedata_cache.json
    python sync_gamedata.py --snapshot      # fetch from GitHub -> cache + committed snapshot
    python sync_gamedata.py --check         # compare loaded version vs GitHub changelog.ts
    python sync_gamedata.py --local <dir>   # read from a local game-data dir instead
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ENGINE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(ENGINE_DIR))

from bblab import gamedata_loader as gl  # noqa: E402


def _print_counts(bundle: dict) -> None:
    print(
        f"  enemies={len(bundle['enemies'])}, "
        f"weapons={len(bundle['equipment']['weapons'])}, "
        f"armors={len(bundle['equipment']['armors'])}, "
        f"armorMods={len(bundle['equipment']['armorModifications'])}, "
        f"force={len(bundle['equipment']['forceAbilities'])}, "
        f"gadgets={len(bundle['equipment']['gadgets'])}, "
        f"conditions={len(bundle['rules']['conditions'])}"
    )


def main() -> int:
    args = sys.argv[1:]
    write_snap = "--snapshot" in args
    check = "--check" in args
    local_dir: str | None = None
    if "--local" in args:
        idx = args.index("--local")
        if idx + 1 >= len(args):
            print("ERROR: --local requires a path to the repo root or client/src/lib/game-data.")
            return 1
        local_dir = args[idx + 1]

    if local_dir is not None:
        resolved = gl._resolve_gamedata_dir(local_dir)
        if resolved is None:
            print(f"ERROR: Could not find game-data/*.ts at {local_dir}")
            return 1
        bundle = gl.load_from_dir(resolved)
        if check:
            snap_path = gl.SNAPSHOT_PATH
            if not snap_path.is_file():
                print(f"OUTDATED: snapshot missing at {snap_path}")
                return 2
            snap = json.loads(snap_path.read_text(encoding="utf-8"))
            payload = {k: v for k, v in bundle.items() if k != "source"}
            if snap == payload:
                print(f"OK: snapshot matches local v{bundle['version']} ({resolved})")
                return 0
            print(f"OUTDATED: snapshot v{snap.get('version')} != local v{bundle['version']}")
            return 2
        gl._write_bundle(bundle, gl.CACHE_PATH)
        if write_snap:
            gl._write_bundle(bundle, gl.SNAPSHOT_PATH)
        print(f"Synced v{bundle['version']} from local dir: {resolved}")
        _print_counts(bundle)
        return 0

    if check:
        remote_sha = gl.fetch_remote_sha(timeout=6)
        if remote_sha and gl.REMOTE_SHA:
            if remote_sha == gl.REMOTE_SHA:
                print(f"OK: loaded v{gl.VERSION} @ {gl.REMOTE_SHA[:7]} ({gl.SOURCE}) matches GitHub")
                return 0
            print(f"OUTDATED: loaded v{gl.VERSION} @ {gl.REMOTE_SHA[:7]} != GitHub @ {remote_sha[:7]}")
            return 2
        remote_ver = gl.fetch_remote_version()
        if remote_ver == gl.VERSION and not remote_sha:
            print(f"OK: loaded v{gl.VERSION} ({gl.SOURCE}) matches GitHub v{remote_ver}")
            return 0
        sha_info = f" @ {remote_sha[:7]}" if remote_sha else ""
        print(f"OUTDATED: loaded v{gl.VERSION} ({gl.SOURCE}) vs GitHub v{remote_ver}{sha_info} (missing commit SHA)")
        return 2

    bundle = gl.sync_from_github(write_committed_snapshot=write_snap)
    sha_tag = f" @ {bundle['remote_sha'][:7]}" if bundle.get("remote_sha") else ""
    print(f"Synced v{bundle['version']}{sha_tag} directly from GitHub:")
    print(f"  url:   {gl.REMOTE_BASE_URL}")
    print(f"  cache: {gl.CACHE_PATH}")
    if write_snap:
        print(f"  snap:  {gl.SNAPSHOT_PATH}")
    _print_counts(bundle)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
