"""Refresh or verify the bundled offline game-data snapshot from the live Blades & Blasters repo.

Usage:
    python sync_gamedata.py           # write alpha4_engine/data/gamedata_snapshot.json
    python sync_gamedata.py --check   # check whether snapshot matches live game-data/*.ts
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ENGINE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(ENGINE_DIR))

from bblab import gamedata_loader as gl  # noqa: E402


def main() -> int:
    check = "--check" in sys.argv
    gd_dir = gl._resolve_gamedata_dir()
    if gd_dir is None:
        print("ERROR: Could not find live Blades & Blasters game-data/*.ts directory.")
        print("Set BB_GAMEDATA_DIR to your repo root or client/src/lib/game-data folder.")
        return 1

    live = gl.load_from_dir(gd_dir)
    payload = {k: v for k, v in live.items() if k != "source"}

    if check:
        if not gl.SNAPSHOT_PATH.is_file():
            print(f"OUTDATED: snapshot missing at {gl.SNAPSHOT_PATH}")
            return 2
        snap = json.loads(gl.SNAPSHOT_PATH.read_text(encoding="utf-8"))
        if snap == payload:
            print(f"OK: snapshot matches live v{live['version']} ({gd_dir})")
            return 0
        print(f"OUTDATED: snapshot v{snap.get('version')} != live v{live['version']}")
        return 2

    gl.write_snapshot(gl.SNAPSHOT_PATH, gd_dir)
    print(f"Synced v{live['version']} from {gd_dir}")
    print(f"Wrote {gl.SNAPSHOT_PATH}")
    print(
        f"  enemies={len(live['enemies'])}, "
        f"weapons={len(live['equipment']['weapons'])}, "
        f"armors={len(live['equipment']['armors'])}, "
        f"armorMods={len(live['equipment']['armorModifications'])}, "
        f"force={len(live['equipment']['forceAbilities'])}, "
        f"gadgets={len(live['equipment']['gadgets'])}, "
        f"conditions={len(live['rules']['conditions'])}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
