"""
Blades & Blasters — Combat Lab Desktop GUI (Tkinter / pure Python stdlib).

Includes:
- Preset single encounters
- Custom Builder with exact port of the website's ±10% EP encounter generator
- Multi-Encounter Day runner to model depleting HP, Bacta, Hit Dice, FP/EC, and supplies
- Event trace viewer and CSV / JSON exports

Run from C:\\Users\\adria\\source\\SWRPG\\B&BCombatLab:
    python combat_lab_gui.py  (or double-click launch_gui.bat)
"""
from __future__ import annotations

import csv
import json
import os
import random
import sys
import threading
import time
import tkinter as tk
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

ENGINE_DIR = Path(__file__).resolve().parent / "alpha4_engine"
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))

# Pull any newer GitHub commit before importing catalogue/ENEMIES so changes apply on first launch.
from bblab import gamedata_loader as gl  # noqa: E402
if __name__ == "__main__" and gl.auto_refresh_cache(timeout=4):
    gl.reload_bundle()
from bblab.catalogue import ENEMIES  # noqa: E402
from bblab.day_runner import DayStage, run_day_route  # noqa: E402
from bblab.encounter_generator import (  # noqa: E402
    BOSS_PREFERENCES,
    GENERATOR_FACTIONS,
    available_encounter_styles,
    generate_encounter,
    roster_to_enemy_specs,
)
from bblab.scenarios import (  # noqa: E402
    PARTIES,
    ROSTERS,
    calculate_ep_budget,
    custom_scenario,
    scenario,
)

MAPS = ["cover", "open", "urban", "fortified", "industrial", "long", "corridor"]
LEVELS = [1, 3, 5, 8, 12, 16, 18]
PRESET_LEVELS = ["Pregen (L5)"] + [str(x) for x in LEVELS]
APPROACHES = ["generalist", "combat", "utility"]
AI_MODES = ["competent", "coordinated", "cautious", "basic"]
OBJECTIVES = ["clear", "extract", "hold"]
RULESET_VERSION = f"v{gl.VERSION}" + (f" @ {gl.REMOTE_SHA[:7]}" if gl.REMOTE_SHA else "")
if gl.SOURCE.startswith("local:"):
    DATA_MODE = "local override"
elif gl.SOURCE.startswith("github-cache:"):
    DATA_MODE = "github cache"
else:
    DATA_MODE = "snapshot"
DIFFICULTIES = [
    ("Easy (50%)", 50),
    ("Moderate (75%)", 75),
    ("Standard (100%)", 100),
    ("Hard (125%)", 125),
    ("Severe (150%)", 150),
    ("Overwhelming (200%)", 200),
]
DIFF_PCTS = [50, 75, 100, 125, 150, 200]

SUBCLASSES = sorted({sub for group in PARTIES.values() for sub in group})
FACTIONS = ["All Factions"] + sorted({e["faction"] for e in ENEMIES})
ENEMY_BY_LABEL = {
    f"{e['name']} ({e.get('encounterPoints', '—')} EP · {e['faction']})": e for e in ENEMIES
}
SPECS_FOR_SPECFORCE = ["Infiltrator", "Sniper", "Demolitionist", "Commander"]


def _run_single_trial(args: tuple) -> dict:
    """Module-level worker for ProcessPoolExecutor (pickle-safe on Windows spawn)."""
    cfg, i = args
    seed = cfg["start_seed"] + i
    want_trace = i == cfg["trials"] - 1
    want_day_trace = cfg["trials"] <= 50 or i < 25 or want_trace

    if cfg["tab_idx"] == 2:
        rs, srows, eng = run_day_route(
            stages=cfg["stages"],
            party_specs=cfg["day_party"],
            seed=seed,
            mode=cfg["pc_ai"],
            enemy_mode=cfg["enemy_ai"],
            profile_kind="source",
            ruleset=cfg["ruleset"],
            trace_last=want_day_trace,
        )
        return {
            "kind": "day",
            "seed": seed,
            "rs": rs,
            "srows": srows,
            "events": [asdict(ev) for ev in eng.events] if (want_trace and eng is not None) else None,
            "actor_names": {a.id: a.name for a in eng.actors.values()} if (want_trace and eng is not None) else None,
        }
    if cfg["tab_idx"] == 1:
        row, eng = custom_scenario(
            party_specs=cfg["custom_party"],
            enemy_specs=cfg["custom_enemies"],
            map_name=cfg["map_name"],
            surprise=cfg["surprise"],
            seed=seed,
            mode=cfg["pc_ai"],
            enemy_mode=cfg["enemy_ai"],
            objective_kind=cfg["objective"],
            max_rounds=cfg["max_rounds"],
            profile_kind="source",
            trace=want_trace,
            ruleset=cfg["ruleset"],
        )
        return {
            "kind": "single",
            "seed": seed,
            "row": row,
            "events": [asdict(ev) for ev in eng.events] if want_trace else None,
            "actor_names": {a.id: a.name for a in eng.actors.values()} if want_trace else None,
        }
    row, eng = scenario(
        party=cfg["party"],
        roster=cfg["roster"],
        map_name=cfg["map_name"],
        surprise=cfg["surprise"],
        level=cfg["level"],
        seed=seed,
        mode=cfg["pc_ai"],
        objective_kind=cfg["objective"],
        trace=want_trace,
        profile_kind=cfg["profile"],
        approach=cfg["approach"],
        ruleset=cfg["ruleset"],
    )
    return {
        "kind": "single",
        "seed": seed,
        "row": row,
        "events": [asdict(ev) for ev in eng.events] if want_trace else None,
        "actor_names": {a.id: a.name for a in eng.actors.values()} if want_trace else None,
    }


class CombatLabApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(f"Blades & Blasters — Combat Lab ({RULESET_VERSION} · {DATA_MODE})")
        self.geometry("1320x840")
        self.minsize(1060, 700)

        self._style = ttk.Style(self)
        try:
            self._style.theme_use("vista" if "vista" in self._style.theme_names() else "clam")
        except tk.TclError:
            pass

        self._cancel_event = threading.Event()
        self._worker: threading.Thread | None = None
        self._rows: list[dict] = []
        self._day_routes: list[dict] = []
        self._day_stages: list[dict] = []
        self._day_stage_count = 0
        self._last_events: list[dict] = []
        self._last_actor_names: dict[str, str] = {}
        self._breakdown_seed_map: dict[str, int] = {}
        self._breakdown_stages: list[dict] = []
        self._sort_reverse: dict[str, bool] = {}

        # Custom builder state
        self._custom_party: list[tuple[str, int, str]] = [
            ("Guardian", 5, "generalist"),
            ("Commando", 5, "generalist"),
            ("Operative", 5, "generalist"),
            ("Sage", 5, "generalist"),
        ]
        self._custom_enemies: list[tuple[str, int, str | None]] = [
            ("B1 Battle Droid", 4, None),
            ("B2 Super Battle Droid", 2, None),
        ]

        # Multi-encounter day state (default: 4 Standard no-rest skirmish day)
        self._stages: list[DayStage] = [
            DayStage(source="generated", faction="Clones", difficulty_pct=100, style="Mixed", rest_before="none"),
            DayStage(source="generated", faction="Droid Forces", difficulty_pct=100, style="Mixed", rest_before="none"),
            DayStage(source="generated", faction="Galactic Empire", difficulty_pct=100, style="Mixed", rest_before="none"),
            DayStage(source="generated", faction="Clones", difficulty_pct=100, style="Mixed", rest_before="none"),
        ]

        self._build_ui()
        self._refresh_custom_lists()
        self._refresh_enemy_picker()
        self._sync_gen_styles()
        self._sync_day_styles()
        self._refresh_stage_list()
        # Non-blocking background check against GitHub main so updates pull automatically.
        self.after(300, self._start_github_check)

    def _build_ui(self) -> None:
        paned = ttk.Panedwindow(self, orient=tk.HORIZONTAL)
        paned.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)

        left = ttk.Frame(paned, width=445)
        right = ttk.Frame(paned)
        paned.add(left, weight=0)
        paned.add(right, weight=1)

        # ---------------- LEFT: Scenario controls ----------------
        self._mode_tabs = ttk.Notebook(left)
        self._mode_tabs.pack(fill=tk.BOTH, expand=True)

        preset_tab = ttk.Frame(self._mode_tabs, padding=10)
        custom_tab = ttk.Frame(self._mode_tabs, padding=8)
        day_tab = ttk.Frame(self._mode_tabs, padding=8)
        self._mode_tabs.add(preset_tab, text="Preset")
        self._mode_tabs.add(custom_tab, text="Custom + Generator")
        self._mode_tabs.add(day_tab, text="Multi-Encounter Day")

        self._build_preset_tab(preset_tab)
        self._build_custom_tab(custom_tab)
        self._build_day_tab(day_tab)

        # Shared combat settings
        shared = ttk.LabelFrame(left, text="Combat Settings", padding=8)
        shared.pack(fill=tk.X, pady=(6, 0))

        self.var_ruleset = tk.StringVar(value=RULESET_VERSION)
        self.var_map = tk.StringVar(value="cover")
        self.var_pc_ai = tk.StringVar(value="competent")
        self.var_enemy_ai = tk.StringVar(value="competent")
        self.var_objective = tk.StringVar(value="clear")
        self.var_max_rounds = tk.IntVar(value=12)
        self.var_seed = tk.IntVar(value=1)
        self.var_trials = tk.IntVar(value=10)
        self.var_surprise = tk.BooleanVar(value=False)

        ttk.Label(shared, text="Data:").grid(row=0, column=0, sticky="w", padx=(0, 2), pady=2)
        ttk.Label(shared, text=f"{RULESET_VERSION} ({DATA_MODE})", font=("Segoe UI", 9, "bold")).grid(row=0, column=1, sticky="w", pady=2)
        self._add_combo(shared, 0, 2, "Map:", self.var_map, MAPS)
        self._add_combo(shared, 1, 0, "PC AI:", self.var_pc_ai, AI_MODES)
        self._add_combo(shared, 1, 2, "Enemy AI:", self.var_enemy_ai, AI_MODES)
        self._add_combo(shared, 2, 0, "Objective:", self.var_objective, OBJECTIVES)
        ttk.Label(shared, text="Max Rds:").grid(row=2, column=2, sticky="w", padx=(8, 2), pady=2)
        ttk.Spinbox(shared, from_=1, to=30, textvariable=self.var_max_rounds, width=8).grid(row=2, column=3, sticky="ew", pady=2)
        ttk.Label(shared, text="Start Seed:").grid(row=3, column=0, sticky="w", padx=(0, 2), pady=2)
        ttk.Spinbox(shared, from_=0, to=999999, textvariable=self.var_seed, width=10).grid(row=3, column=1, sticky="ew", pady=2)
        ttk.Label(shared, text="Trials:").grid(row=3, column=2, sticky="w", padx=(8, 2), pady=2)
        ttk.Spinbox(shared, from_=1, to=500, textvariable=self.var_trials, width=8).grid(row=3, column=3, sticky="ew", pady=2)
        ttk.Checkbutton(shared, text="PCs start Surprised (single / default stage)", variable=self.var_surprise).grid(row=4, column=0, columnspan=3, sticky="w", pady=(3, 0))
        ttk.Button(shared, text="AI Info ?", width=10, command=self._show_ai_info).grid(row=4, column=3, sticky="e", pady=(3, 0))
        shared.columnconfigure(1, weight=1)
        shared.columnconfigure(3, weight=1)

        actions = ttk.Frame(left)
        actions.pack(fill=tk.X, pady=(6, 0))
        self.btn_run = ttk.Button(actions, text="Run Trials", command=self._start_run)
        self.btn_run.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 4))
        self.btn_stop = ttk.Button(actions, text="Stop", command=self._stop_run, state=tk.DISABLED)
        self.btn_stop.pack(side=tk.LEFT)

        self.progress = ttk.Progressbar(left, mode="determinate")
        self.progress.pack(fill=tk.X, pady=(5, 2))
        self.lbl_status = ttk.Label(left, text=f"Ready ({RULESET_VERSION} · {DATA_MODE} · {len(ENEMIES)} enemies · ±10% generator)")
        self.lbl_status.pack(anchor="w")

        # ---------------- RIGHT: Results & Trace ----------------
        self._right_tabs = ttk.Notebook(right)
        self._right_tabs.pack(fill=tk.BOTH, expand=True)

        results_tab = ttk.Frame(self._right_tabs, padding=8)
        day_res_tab = ttk.Frame(self._right_tabs, padding=8)
        day_bd_tab = ttk.Frame(self._right_tabs, padding=8)
        trace_tab = ttk.Frame(self._right_tabs, padding=8)
        notes_tab = ttk.Frame(self._right_tabs, padding=12)
        self._right_tabs.add(results_tab, text="Single-Encounter Results")
        self._right_tabs.add(day_res_tab, text="Day Attrition")
        self._right_tabs.add(day_bd_tab, text="Day Breakdown")
        self._right_tabs.add(trace_tab, text="Last Trial Event Trace")
        self._right_tabs.add(notes_tab, text="Rules & Data Source")

        self._build_results_tab(results_tab)
        self._build_day_results_tab(day_res_tab)
        self._build_day_breakdown_tab(day_bd_tab)
        self._build_trace_tab(trace_tab)
        self._build_notes_tab(notes_tab)

    def _add_combo(self, parent, row, col, label, var, values):
        ttk.Label(parent, text=label).grid(row=row, column=col, sticky="w", padx=(8 if col else 0, 2), pady=2)
        cb = ttk.Combobox(parent, textvariable=var, values=values, state="readonly", width=13)
        cb.grid(row=row, column=col + 1, sticky="ew", pady=2)
        return cb

    # ---------------- Left Tab 1: Preset ----------------
    def _build_preset_tab(self, parent: ttk.Frame) -> None:
        self.var_party = tk.StringVar(value="mixed")
        self.var_roster = tk.StringVar(value="droids")
        self.var_level = tk.StringVar(value="Pregen (L5)")
        self.var_profile = tk.StringVar(value="source")
        self.var_approach = tk.StringVar(value="generalist")

        ttk.Label(parent, text="Party Preset:").grid(row=0, column=0, sticky="w", pady=4)
        ttk.Combobox(parent, textvariable=self.var_party, values=list(PARTIES.keys()), state="readonly").grid(row=0, column=1, sticky="ew", pady=4)
        ttk.Label(parent, text="Enemy Roster:").grid(row=1, column=0, sticky="w", pady=4)
        ttk.Combobox(parent, textvariable=self.var_roster, values=list(ROSTERS.keys()), state="readonly").grid(row=1, column=1, sticky="ew", pady=4)
        ttk.Label(parent, text="Party Level:").grid(row=2, column=0, sticky="w", pady=4)
        ttk.Combobox(parent, textvariable=self.var_level, values=PRESET_LEVELS, state="readonly").grid(row=2, column=1, sticky="ew", pady=4)
        ttk.Label(parent, text="Profile Type:").grid(row=3, column=0, sticky="w", pady=4)
        ttk.Combobox(parent, textvariable=self.var_profile, values=["source", "legacy"], state="readonly").grid(row=3, column=1, sticky="ew", pady=4)
        ttk.Label(parent, text="Build Approach:").grid(row=4, column=0, sticky="w", pady=4)
        ttk.Combobox(parent, textvariable=self.var_approach, values=APPROACHES, state="readonly").grid(row=4, column=1, sticky="ew", pady=4)

        note = (
            "Tip: Select 'Pregen (L5)' to run any preset roster including the new\n"
            "v0.3.85 factions (beasts, criminals, security). Numbered levels use\n"
            "legacy_rosters.csv (clones, droids, imperials, rebels).\n\n"
            "Use the 'Custom + Generator' tab to roll encounters with the\n"
            "website's ±10% EP-band generator, or 'Multi-Encounter Day' to\n"
            "simulate resource depletion across multiple fights."
        )
        ttk.Label(parent, text=note, foreground="#555555", justify=tk.LEFT).grid(row=5, column=0, columnspan=2, sticky="w", pady=(10, 0))
        parent.columnconfigure(1, weight=1)

    # ---------------- Left Tab 2: Custom + Encounter Generator ----------------
    def _build_custom_tab(self, parent: ttk.Frame) -> None:
        ep_bar = ttk.Frame(parent)
        ep_bar.pack(fill=tk.X, pady=(0, 4))
        self.var_diff = tk.StringVar(value="Standard (100%)")
        ttk.Combobox(ep_bar, textvariable=self.var_diff, values=[d[0] for d in DIFFICULTIES], state="readonly", width=18).pack(side=tk.LEFT)
        self.var_diff.trace_add("write", lambda *_: self._update_ep_banner())
        self.lbl_ep = ttk.Label(ep_bar, text="EP: — / —", font=("Segoe UI", 9, "bold"))
        self.lbl_ep.pack(side=tk.RIGHT)

        # Party builder
        pbox = ttk.LabelFrame(parent, text="Custom Party (1–6 PCs)", padding=4)
        pbox.pack(fill=tk.BOTH, expand=True, pady=(0, 4))
        p_ctrl = ttk.Frame(pbox)
        p_ctrl.pack(fill=tk.X)
        self.var_c_sub = tk.StringVar(value=SUBCLASSES[0])
        self.var_c_lvl = tk.IntVar(value=5)
        self.var_c_app = tk.StringVar(value="generalist")
        ttk.Combobox(p_ctrl, textvariable=self.var_c_sub, values=SUBCLASSES, state="readonly", width=13).pack(side=tk.LEFT, padx=(0, 2))
        ttk.Combobox(p_ctrl, textvariable=self.var_c_lvl, values=LEVELS, state="readonly", width=4).pack(side=tk.LEFT, padx=(0, 2))
        ttk.Combobox(p_ctrl, textvariable=self.var_c_app, values=APPROACHES, state="readonly", width=10).pack(side=tk.LEFT, padx=(0, 2))
        ttk.Button(p_ctrl, text="+", width=3, command=self._add_custom_pc).pack(side=tk.LEFT)
        ttk.Button(p_ctrl, text="−", width=3, command=self._remove_custom_pc).pack(side=tk.LEFT, padx=(2, 0))
        self.list_party = tk.Listbox(pbox, height=4)
        self.list_party.pack(fill=tk.BOTH, expand=True, pady=(3, 0))

        # Website Encounter Generator bar
        gbox = ttk.LabelFrame(parent, text="Generate Encounter (Website ±10% Algorithm)", padding=4)
        gbox.pack(fill=tk.X, pady=(0, 4))
        g_row1 = ttk.Frame(gbox)
        g_row1.pack(fill=tk.X)
        self.var_g_faction = tk.StringVar(value=GENERATOR_FACTIONS[0])
        self.var_g_style = tk.StringVar(value="Mixed")
        self.var_g_boss = tk.StringVar(value="automatic")
        self.var_g_max = tk.StringVar(value="")

        cb_gf = ttk.Combobox(g_row1, textvariable=self.var_g_faction, values=GENERATOR_FACTIONS, state="readonly", width=15)
        cb_gf.pack(side=tk.LEFT, padx=(0, 3))
        cb_gf.bind("<<ComboboxSelected>>", lambda _e: self._sync_gen_styles())
        self.cb_g_style = ttk.Combobox(g_row1, textvariable=self.var_g_style, state="readonly", width=13)
        self.cb_g_style.pack(side=tk.LEFT, padx=(0, 3))
        ttk.Button(g_row1, text="Generate", command=self._generate_custom_roster).pack(side=tk.LEFT, fill=tk.X, expand=True)

        g_row2 = ttk.Frame(gbox)
        g_row2.pack(fill=tk.X, pady=(3, 0))
        ttk.Label(g_row2, text="Bosses:").pack(side=tk.LEFT)
        ttk.Combobox(g_row2, textvariable=self.var_g_boss, values=list(BOSS_PREFERENCES), state="readonly", width=10).pack(side=tk.LEFT, padx=(3, 8))
        ttk.Label(g_row2, text="Max #:").pack(side=tk.LEFT)
        ttk.Entry(g_row2, textvariable=self.var_g_max, width=5).pack(side=tk.LEFT, padx=(3, 6))
        self.lbl_gen_status = ttk.Label(g_row2, text="", foreground="#555555")
        self.lbl_gen_status.pack(side=tk.LEFT, fill=tk.X, expand=True)

        # Enemy manual list
        ebox = ttk.LabelFrame(parent, text=f"Enemies (all {len(ENEMIES)} {RULESET_VERSION} units)", padding=4)
        ebox.pack(fill=tk.BOTH, expand=True)
        e_filter = ttk.Frame(ebox)
        e_filter.pack(fill=tk.X)
        self.var_c_faction = tk.StringVar(value="All Factions")
        cb_fac = ttk.Combobox(e_filter, textvariable=self.var_c_faction, values=FACTIONS, state="readonly", width=15)
        cb_fac.pack(side=tk.LEFT, padx=(0, 3))
        cb_fac.bind("<<ComboboxSelected>>", lambda _e: self._refresh_enemy_picker())
        ttk.Label(e_filter, text="Qty:").pack(side=tk.LEFT)
        self.var_c_qty = tk.IntVar(value=1)
        ttk.Spinbox(e_filter, from_=1, to=12, textvariable=self.var_c_qty, width=4).pack(side=tk.LEFT, padx=(2, 4))
        ttk.Button(e_filter, text="+ Add", width=6, command=self._add_custom_enemy).pack(side=tk.LEFT)
        ttk.Button(e_filter, text="−", width=3, command=self._remove_custom_enemy).pack(side=tk.LEFT, padx=(2, 0))

        self.var_c_enemy = tk.StringVar()
        self.cb_enemy = ttk.Combobox(ebox, textvariable=self.var_c_enemy, state="readonly")
        self.cb_enemy.pack(fill=tk.X, pady=(3, 0))
        self.cb_enemy.bind("<<ComboboxSelected>>", lambda _e: self._toggle_spec_picker())

        self.spec_row = ttk.Frame(ebox)
        self.var_c_spec = tk.StringVar(value="Infiltrator")
        ttk.Label(self.spec_row, text="SpecForce Role:").pack(side=tk.LEFT)
        ttk.Combobox(self.spec_row, textvariable=self.var_c_spec, values=SPECS_FOR_SPECFORCE, state="readonly", width=14).pack(side=tk.LEFT, padx=(4, 0))

        self.list_enemies = tk.Listbox(ebox, height=4)
        self.list_enemies.pack(fill=tk.BOTH, expand=True, pady=(3, 0))

    # ---------------- Left Tab 3: Multi-Encounter Day ----------------
    def _build_day_tab(self, parent: ttk.Frame) -> None:
        pbox = ttk.LabelFrame(parent, text="Day Party", padding=4)
        pbox.pack(fill=tk.X, pady=(0, 5))
        r1 = ttk.Frame(pbox)
        r1.pack(fill=tk.X)
        self.var_d_party = tk.StringVar(value="mixed")
        self.var_d_level = tk.IntVar(value=5)
        self.var_d_approach = tk.StringVar(value="generalist")
        ttk.Combobox(
            r1,
            textvariable=self.var_d_party,
            values=["Use Custom Builder Party"] + list(PARTIES.keys()),
            state="readonly",
            width=22,
        ).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Label(r1, text="Lv:").pack(side=tk.LEFT)
        ttk.Combobox(r1, textvariable=self.var_d_level, values=LEVELS, state="readonly", width=4).pack(side=tk.LEFT, padx=(2, 4))
        ttk.Combobox(r1, textvariable=self.var_d_approach, values=APPROACHES, state="readonly", width=10).pack(side=tk.LEFT)

        qrow = ttk.Frame(parent)
        qrow.pack(fill=tk.X, pady=(0, 4))
        ttk.Button(qrow, text="4 Std (No Rest)", command=lambda: self._load_day_preset("4std")).pack(side=tk.LEFT, padx=(0, 3))
        ttk.Button(qrow, text="3+SR+Boss", command=lambda: self._load_day_preset("sr_boss")).pack(side=tk.LEFT, padx=(0, 3))
        ttk.Button(qrow, text="2+LR+2", command=lambda: self._load_day_preset("lr_split")).pack(side=tk.LEFT)

        sbox = ttk.LabelFrame(parent, text="Add Encounter or Rest (up to 10 encounters + rests)", padding=4)
        sbox.pack(fill=tk.X, pady=(0, 4))
        sr1 = ttk.Frame(sbox)
        sr1.pack(fill=tk.X)
        self.var_s_source = tk.StringVar(value="generated")
        self.var_s_faction = tk.StringVar(value="Droid Forces")
        self.var_s_diff = tk.IntVar(value=100)
        cb_src = ttk.Combobox(sr1, textvariable=self.var_s_source, values=["generated", "preset"], state="readonly", width=9)
        cb_src.pack(side=tk.LEFT, padx=(0, 3))
        cb_src.bind("<<ComboboxSelected>>", lambda _e: self._sync_day_styles())
        self.cb_s_target = ttk.Combobox(sr1, textvariable=self.var_s_faction, state="readonly", width=16)
        self.cb_s_target.pack(side=tk.LEFT, padx=(0, 3), fill=tk.X, expand=True)
        self.cb_s_target.bind("<<ComboboxSelected>>", lambda _e: self._sync_day_styles())
        ttk.Label(sr1, text="%:").pack(side=tk.LEFT)
        ttk.Combobox(sr1, textvariable=self.var_s_diff, values=DIFF_PCTS, state="readonly", width=5).pack(side=tk.LEFT, padx=(2, 0))

        sr2 = ttk.Frame(sbox)
        sr2.pack(fill=tk.X, pady=(3, 0))
        self.var_s_style = tk.StringVar(value="Mixed")
        self.var_s_boss = tk.StringVar(value="automatic")
        ttk.Label(sr2, text="Style:").pack(side=tk.LEFT)
        self.cb_s_style = ttk.Combobox(sr2, textvariable=self.var_s_style, state="readonly", width=13)
        self.cb_s_style.pack(side=tk.LEFT, padx=(3, 8))
        ttk.Label(sr2, text="Bosses:").pack(side=tk.LEFT)
        self.cb_s_boss = ttk.Combobox(sr2, textvariable=self.var_s_boss, values=list(BOSS_PREFERENCES), state="readonly", width=10)
        self.cb_s_boss.pack(side=tk.LEFT, padx=(3, 0), fill=tk.X, expand=True)

        sr3 = ttk.Frame(sbox)
        sr3.pack(fill=tk.X, pady=(4, 0))
        ttk.Button(sr3, text="+ Add Encounter", command=self._add_stage).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 3))
        ttk.Button(sr3, text="+ Short Rest", command=lambda: self._add_rest_stage("short")).pack(side=tk.LEFT, padx=(0, 3))
        ttk.Button(sr3, text="+ Long Rest", command=lambda: self._add_rest_stage("long")).pack(side=tk.LEFT)

        lbox = ttk.LabelFrame(parent, text="Day Sequence", padding=4)
        lbox.pack(fill=tk.BOTH, expand=True)
        self.list_stages = tk.Listbox(lbox, height=7)
        self.list_stages.pack(fill=tk.BOTH, expand=True)
        b_row = ttk.Frame(lbox)
        b_row.pack(fill=tk.X, pady=(3, 0))
        ttk.Button(b_row, text="Up", width=5, command=lambda: self._move_stage(-1)).pack(side=tk.LEFT, padx=(0, 2))
        ttk.Button(b_row, text="Down", width=6, command=lambda: self._move_stage(1)).pack(side=tk.LEFT, padx=(0, 2))
        ttk.Button(b_row, text="Remove", width=8, command=self._remove_stage).pack(side=tk.LEFT, padx=(0, 2))
        ttk.Button(b_row, text="Clear", width=6, command=self._clear_stages).pack(side=tk.RIGHT)

    # ---------------- Right Tabs ----------------
    def _build_results_tab(self, parent: ttk.Frame) -> None:
        kpi_frame = ttk.Frame(parent)
        kpi_frame.pack(fill=tk.X, pady=(0, 8))
        self._kpis: dict[str, ttk.Label] = {}
        kpi_specs = [
            ("completion", "Completion %"),
            ("down", "≥1 Down %"),
            ("death", "≥1 Death %"),
            ("rounds", "Avg Rounds"),
            ("hp", "Mean HP Left %"),
            ("ep", "EP / Budget"),
        ]
        for i, (key, title) in enumerate(kpi_specs):
            box = ttk.LabelFrame(kpi_frame, text=title, padding=6)
            box.grid(row=0, column=i, sticky="ew", padx=2)
            lbl = ttk.Label(box, text="—", font=("Segoe UI", 12, "bold"), anchor="center")
            lbl.pack(fill=tk.X)
            self._kpis[key] = lbl
            kpi_frame.columnconfigure(i, weight=1)

        btn_bar = ttk.Frame(parent)
        btn_bar.pack(fill=tk.X, pady=(0, 6))
        self.btn_export_csv = ttk.Button(btn_bar, text="Export CSV…", command=self._export_csv, state=tk.DISABLED)
        self.btn_export_csv.pack(side=tk.LEFT, padx=(0, 4))
        self.btn_export_trace = ttk.Button(btn_bar, text="Export Last Trace JSON…", command=self._export_trace, state=tk.DISABLED)
        self.btn_export_trace.pack(side=tk.LEFT)
        self.lbl_summary_note = ttk.Label(btn_bar, text="", foreground="#555555")
        self.lbl_summary_note.pack(side=tk.RIGHT)

        cols = ("seed", "outcome", "rounds", "hp", "downed", "deaths", "attacks", "dmg_out", "dmg_in", "healing", "deflects")
        headings = {
            "seed": "Seed", "outcome": "Outcome", "rounds": "Rds", "hp": "HP Left",
            "downed": "Downs", "deaths": "Deaths", "attacks": "Atks", "dmg_out": "Dmg→Foe",
            "dmg_in": "Dmg→PC", "healing": "Heal", "deflects": "Defl",
        }
        widths = {"seed": 55, "outcome": 80, "rounds": 46, "hp": 80, "downed": 52, "deaths": 52, "attacks": 50, "dmg_out": 70, "dmg_in": 66, "healing": 52, "deflects": 46}

        tree_wrap = ttk.Frame(parent)
        tree_wrap.pack(fill=tk.BOTH, expand=True)
        self.tree = ttk.Treeview(tree_wrap, columns=cols, show="headings")
        for c in cols:
            self.tree.heading(c, text=headings[c], command=lambda col=c: self._sort_tree(col))
            self.tree.column(c, width=widths[c], anchor="center")
        ysb = ttk.Scrollbar(tree_wrap, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=ysb.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        ysb.pack(side=tk.RIGHT, fill=tk.Y)

    def _build_day_results_tab(self, parent: ttk.Frame) -> None:
        dkpi = ttk.Frame(parent)
        dkpi.pack(fill=tk.X, pady=(0, 8))
        self._day_kpis: dict[str, ttk.Label] = {}
        specs = [
            ("cleared", "Cleared All %"),
            ("stages", "Avg Cleared"),
            ("down", "≥1 Down %"),
            ("death", "≥1 Death %"),
            ("hp", "Final HP %"),
            ("rounds", "Total Rounds"),
        ]
        for i, (k, title) in enumerate(specs):
            box = ttk.LabelFrame(dkpi, text=title, padding=6)
            box.grid(row=0, column=i, sticky="ew", padx=2)
            lbl = ttk.Label(box, text="—", font=("Segoe UI", 12, "bold"), anchor="center")
            lbl.pack(fill=tk.X)
            self._day_kpis[k] = lbl
            dkpi.columnconfigure(i, weight=1)

        dbar = ttk.Frame(parent)
        dbar.pack(fill=tk.X, pady=(0, 6))
        self.btn_export_day_routes = ttk.Button(dbar, text="Export Day Routes CSV…", command=self._export_day_routes, state=tk.DISABLED)
        self.btn_export_day_routes.pack(side=tk.LEFT, padx=(0, 4))
        self.btn_export_day_stages = ttk.Button(dbar, text="Export Stage Details CSV…", command=self._export_day_stages, state=tk.DISABLED)
        self.btn_export_day_stages.pack(side=tk.LEFT, padx=(0, 4))
        self.lbl_day_note = ttk.Label(dbar, text="All N started routes are in each stage's denominator (stopped routes carry forward final state).", foreground="#555555")
        self.lbl_day_note.pack(side=tk.RIGHT)

        scols = ("stage", "source", "rest", "ep", "clear", "down", "death", "hp_pct", "fp", "ec", "bacta", "hd", "rds")
        sheads = {
            "stage": "Stg", "source": "Faction / Roster", "rest": "Rest", "ep": "Avg EP",
            "clear": "Clear %", "down": "Down %", "death": "Death %", "hp_pct": "HP %",
            "fp": "Avg FP", "ec": "Avg EC", "bacta": "Bacta", "hd": "Hit Dice", "rds": "Rds",
        }
        sw = {"stage": 42, "source": 122, "rest": 54, "ep": 62, "clear": 62, "down": 62, "death": 62, "hp_pct": 58, "fp": 56, "ec": 56, "bacta": 50, "hd": 60, "rds": 48}
        wrap = ttk.Frame(parent)
        wrap.pack(fill=tk.BOTH, expand=True)
        self.day_tree = ttk.Treeview(wrap, columns=scols, show="headings", height=10)
        for c in scols:
            self.day_tree.heading(c, text=sheads[c])
            self.day_tree.column(c, width=sw[c], anchor="center")
        ysb = ttk.Scrollbar(wrap, orient=tk.VERTICAL, command=self.day_tree.yview)
        self.day_tree.configure(yscrollcommand=ysb.set)
        self.day_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        ysb.pack(side=tk.RIGHT, fill=tk.Y)
        self.day_tree.bind("<Double-1>", lambda _e: self._right_tabs.select(2))

    def _build_day_breakdown_tab(self, parent: ttk.Frame) -> None:
        top = ttk.Frame(parent)
        top.pack(fill=tk.X, pady=(0, 6))
        ttk.Label(top, text="Run Seed:").pack(side=tk.LEFT)
        self.var_bd_seed = tk.StringVar()
        self.cb_bd_seed = ttk.Combobox(top, textvariable=self.var_bd_seed, state="readonly", width=36)
        self.cb_bd_seed.pack(side=tk.LEFT, padx=(6, 12))
        self.cb_bd_seed.bind("<<ComboboxSelected>>", lambda _e: self._render_day_breakdown_seed())
        ttk.Label(top, text="Click any fight row to view its turn-by-turn log below.", foreground="#555555").pack(side=tk.LEFT)

        split = ttk.Panedwindow(parent, orient=tk.VERTICAL)
        split.pack(fill=tk.BOTH, expand=True)

        top_pane = ttk.LabelFrame(split, text="Fight-by-Fight Composition & Resources", padding=4)
        bot_pane = ttk.LabelFrame(split, text="Turn-by-Turn Log (Selected Fight)", padding=4)
        split.add(top_pane, weight=1)
        split.add(bot_pane, weight=2)

        bcols = ("stg", "source", "ep", "comp", "outcome", "rds", "hp", "downs", "deaths", "fp", "ec", "bacta", "sup")
        bheads = {
            "stg": "Stg", "source": "Faction / Rest", "ep": "EP", "comp": "Actual Composition",
            "outcome": "Outcome", "rds": "Rds", "hp": "HP Left", "downs": "Dns",
            "deaths": "Dth", "fp": "FP", "ec": "EC", "bacta": "Bac", "sup": "Sup",
        }
        bw = {"stg": 36, "source": 115, "ep": 62, "comp": 265, "outcome": 66, "rds": 38, "hp": 68, "downs": 38, "deaths": 38, "fp": 36, "ec": 36, "bacta": 36, "sup": 36}
        tw = ttk.Frame(top_pane)
        tw.pack(fill=tk.BOTH, expand=True)
        self.bd_tree = ttk.Treeview(tw, columns=bcols, show="headings", height=6)
        for c in bcols:
            self.bd_tree.heading(c, text=bheads[c])
            self.bd_tree.column(c, width=bw[c], anchor="w" if c in ("source", "comp") else "center")
        ysb1 = ttk.Scrollbar(tw, orient=tk.VERTICAL, command=self.bd_tree.yview)
        xsb1 = ttk.Scrollbar(tw, orient=tk.HORIZONTAL, command=self.bd_tree.xview)
        self.bd_tree.configure(yscrollcommand=ysb1.set, xscrollcommand=xsb1.set)
        self.bd_tree.grid(row=0, column=0, sticky="nsew")
        ysb1.grid(row=0, column=1, sticky="ns")
        xsb1.grid(row=1, column=0, sticky="ew")
        tw.rowconfigure(0, weight=1)
        tw.columnconfigure(0, weight=1)
        self.bd_tree.bind("<<TreeviewSelect>>", lambda _e: self._on_bd_select())

        fbar = ttk.Frame(bot_pane)
        fbar.pack(fill=tk.X, pady=(0, 4))
        ttk.Label(fbar, text="Actor:").pack(side=tk.LEFT)
        self.var_bd_actor = tk.StringVar(value="ALL")
        self.cb_bd_actor = ttk.Combobox(fbar, textvariable=self.var_bd_actor, values=["ALL"], state="readonly", width=22)
        self.cb_bd_actor.pack(side=tk.LEFT, padx=(4, 10))
        self.cb_bd_actor.bind("<<ComboboxSelected>>", lambda _e: self._render_bd_log())
        ttk.Label(fbar, text="Kind:").pack(side=tk.LEFT)
        self.var_bd_kind = tk.StringVar(value="ALL")
        self.cb_bd_kind = ttk.Combobox(fbar, textvariable=self.var_bd_kind, values=["ALL"], state="readonly", width=18)
        self.cb_bd_kind.pack(side=tk.LEFT, padx=(4, 10))
        self.cb_bd_kind.bind("<<ComboboxSelected>>", lambda _e: self._render_bd_log())
        self.var_bd_compact = tk.BooleanVar(value=True)
        ttk.Checkbutton(fbar, text="Hide bookkeeping (spend/turn_end)", variable=self.var_bd_compact, command=self._render_bd_log).pack(side=tk.LEFT)

        lw = ttk.Frame(bot_pane)
        lw.pack(fill=tk.BOTH, expand=True)
        self.txt_bd_log = tk.Text(lw, wrap=tk.WORD, font=("Consolas", 9), state=tk.DISABLED)
        ysb2 = ttk.Scrollbar(lw, orient=tk.VERTICAL, command=self.txt_bd_log.yview)
        self.txt_bd_log.configure(yscrollcommand=ysb2.set)
        self.txt_bd_log.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        ysb2.pack(side=tk.RIGHT, fill=tk.Y)

    def _build_trace_tab(self, parent: ttk.Frame) -> None:
        top = ttk.Frame(parent)
        top.pack(fill=tk.X, pady=(0, 6))
        ttk.Label(top, text="Kind:").pack(side=tk.LEFT)
        self.var_trace_filter = tk.StringVar(value="ALL")
        self.cb_trace_filter = ttk.Combobox(top, textvariable=self.var_trace_filter, values=["ALL"], state="readonly", width=18)
        self.cb_trace_filter.pack(side=tk.LEFT, padx=(4, 10))
        self.cb_trace_filter.bind("<<ComboboxSelected>>", lambda _e: self._render_trace())
        ttk.Label(top, text="Actor:").pack(side=tk.LEFT)
        self.var_trace_actor = tk.StringVar(value="ALL")
        self.cb_trace_actor = ttk.Combobox(top, textvariable=self.var_trace_actor, values=["ALL"], state="readonly", width=22)
        self.cb_trace_actor.pack(side=tk.LEFT, padx=(4, 10))
        self.cb_trace_actor.bind("<<ComboboxSelected>>", lambda _e: self._render_trace())
        self.var_trace_readable = tk.BooleanVar(value=True)
        ttk.Checkbutton(top, text="Readable Turn-by-Turn", variable=self.var_trace_readable, command=self._render_trace).pack(side=tk.LEFT)

        wrap = ttk.Frame(parent)
        wrap.pack(fill=tk.BOTH, expand=True)
        self.txt_trace = tk.Text(wrap, wrap=tk.NONE, font=("Consolas", 9), state=tk.DISABLED)
        ysb = ttk.Scrollbar(wrap, orient=tk.VERTICAL, command=self.txt_trace.yview)
        xsb = ttk.Scrollbar(wrap, orient=tk.HORIZONTAL, command=self.txt_trace.xview)
        self.txt_trace.configure(yscrollcommand=ysb.set, xscrollcommand=xsb.set)
        self.txt_trace.grid(row=0, column=0, sticky="nsew")
        ysb.grid(row=0, column=1, sticky="ns")
        xsb.grid(row=1, column=0, sticky="ew")
        wrap.rowconfigure(0, weight=1)
        wrap.columnconfigure(0, weight=1)

    def _build_notes_tab(self, parent: ttk.Frame) -> None:
        bar = ttk.Frame(parent)
        bar.pack(fill=tk.X, pady=(0, 8))
        self.btn_sync_gh = ttk.Button(bar, text="Pull Latest from GitHub", command=lambda: self._start_github_sync(force=True))
        self.btn_sync_gh.pack(side=tk.LEFT)
        self.lbl_sync_status = ttk.Label(bar, text=f"Remote: {gl.REMOTE_BASE_URL}", foreground="#555555")
        self.lbl_sync_status.pack(side=tk.LEFT, padx=(8, 0))

        text = (
            f"Blades & Blasters Combat Lab — {RULESET_VERSION} (No Legacy v0.3.30 Balance)\n"
            "==================================================================\n\n"
            f"• Active data source ({DATA_MODE}):\n"
            f"  {gl.SOURCE}\n"
            f"  Loaded: {len(ENEMIES)} enemies, {len(gl.EQUIPMENT['weapons'])} weapons, "
            f"{len(gl.EQUIPMENT['armors'])} armors, {len(gl.EQUIPMENT['armorModifications'])} armor mods,\n"
            f"  {len(gl.EQUIPMENT['forceAbilities'])} Force abilities, {len(gl.EQUIPMENT['gadgets'])} gadgets, "
            f"{len(gl.RULES['conditions'])} conditions.\n"
            "  Pulls directly from GitHub on any machine (cached in gitignored\n"
            "  alpha4_engine/data/gamedata_cache.json), with bundled offline snapshot\n"
            "  fallback and optional BB_GAMEDATA_DIR override for local development.\n\n"
            "• Current ruleset always active (no legacy v0.3.30 toggle):\n"
            "  - Recovery: Short Rest raises HP to half max (no Hit Dice spent);\n"
            "    supplied Long Rest restores full HP/pools and removes 2 Exhaustion;\n"
            "    unsupplied Long Rest grants Short Rest benefits.\n"
            "  - Defense: +1 AC only against attackers with physical Cover.\n"
            "  - Combined Arsenal: +2 Gadget DC after weapon damage this turn.\n"
            "  - Beast: −2 AC / +2 attack & damage at half HP or below.\n"
            "  - Dirty Fighter (+2 / Ruthless +4), Disoriented, Unrelenting (Stunned).\n"
            "  - Force Crush range read live (30ft), Makashi non-stacking +2.\n"
            "  - Armor mod slots/costs/names loaded live from armor.ts.\n\n"
            "• All 29 Beasts, Criminals & Security Forces abilities encoded in\n"
            "  bblab/faction_abilities.py and wired into AI tactics.\n"
            "• Exact port of website ±10% encounter generator & Day Attrition runner.\n"
            "• CLI: `python alpha4_engine/sync_gamedata.py` (--check / --snapshot)."
        )
        lbl = tk.Text(parent, wrap=tk.WORD, font=("Segoe UI", 10), relief=tk.FLAT, height=22)
        lbl.insert("1.0", text)
        lbl.configure(state=tk.DISABLED, background=self.cget("background"))
        lbl.pack(fill=tk.BOTH, expand=True)

    def _start_github_check(self) -> None:
        if gl.SOURCE.startswith("local:"):
            return

        def _check() -> None:
            try:
                remote_sha = gl.fetch_remote_sha(timeout=5)
            except Exception:
                return
            if remote_sha and remote_sha != gl.REMOTE_SHA:
                try:
                    bundle = gl.sync_from_github(timeout=12, ref_sha=remote_sha)
                except Exception as exc:
                    self.after(0, self.lbl_sync_status.configure, {"text": f"GitHub @ {remote_sha[:7]} found (sync failed: {exc})"})
                    return
                msg = f"Updated cache to v{bundle['version']} @ {remote_sha[:7]} — relaunch to load"
                self.after(0, lambda: (self.lbl_sync_status.configure(text=msg), self.lbl_status.configure(text=msg)))

        threading.Thread(target=_check, daemon=True).start()

    def _start_github_sync(self, force: bool = False) -> None:
        self.btn_sync_gh.configure(state=tk.DISABLED)
        self.lbl_sync_status.configure(text="Checking GitHub…")

        def _sync() -> None:
            try:
                remote_sha = gl.fetch_remote_sha(timeout=6)
                if not force and remote_sha and remote_sha == gl.REMOTE_SHA:
                    self.after(0, lambda: (self.btn_sync_gh.configure(state=tk.NORMAL), self.lbl_sync_status.configure(text=f"Already up to date (v{gl.VERSION} @ {remote_sha[:7]}).")))
                    return
                bundle = gl.sync_from_github(timeout=15, ref_sha=remote_sha)
                sha_tag = f" @ {bundle['remote_sha'][:7]}" if bundle.get("remote_sha") else ""
                if bundle.get("remote_sha") and bundle.get("remote_sha") == gl.REMOTE_SHA:
                    msg = f"Refreshed v{bundle['version']}{sha_tag} from GitHub cache."
                else:
                    msg = f"Pulled v{bundle['version']}{sha_tag} from GitHub — relaunch to load!"
                self.after(0, lambda: (self.btn_sync_gh.configure(state=tk.NORMAL), self.lbl_sync_status.configure(text=msg), self.lbl_status.configure(text=msg)))
            except Exception as exc:
                self.after(0, lambda: (self.btn_sync_gh.configure(state=tk.NORMAL), self.lbl_sync_status.configure(text=f"Sync failed: {exc}")))

        threading.Thread(target=_sync, daemon=True).start()

    # ---------------- Custom Builder & Generator Handlers ----------------
    def _sync_gen_styles(self) -> None:
        styles = list(available_encounter_styles(self.var_g_faction.get()))
        self.cb_g_style["values"] = styles
        if self.var_g_style.get() not in styles:
            self.var_g_style.set("Mixed")

    def _generate_custom_roster(self) -> None:
        pct = dict(DIFFICULTIES).get(self.var_diff.get(), 100)
        budget = calculate_ep_budget([lvl for _, lvl, _ in self._custom_party], pct)
        max_raw = self.var_g_max.get().strip()
        max_enemies = None
        if max_raw:
            try:
                max_enemies = int(max_raw)
            except ValueError:
                messagebox.showwarning("Invalid Max #", "Max # must be a positive integer or blank.")
                return

        res = generate_encounter(
            budget=budget,
            faction=self.var_g_faction.get(),
            style=self.var_g_style.get(),
            bosses=self.var_g_boss.get(),
            max_enemies=max_enemies,
            rng=random.random,
        )
        if res.roster is None:
            messagebox.showwarning("Cannot Generate", res.reason)
            return

        self._custom_enemies = roster_to_enemy_specs(res.roster.counts, random.random)
        self._refresh_custom_lists()
        tag = f"OK ({res.roster.spent} EP)" if res.status == "success" else f"Closest ({res.roster.spent} EP, outside {res.min_ep}–{res.max_ep})"
        self.lbl_gen_status.configure(text=tag)
        if res.roster.notes:
            self.lbl_status.configure(text=res.roster.notes[0])

    def _refresh_enemy_picker(self) -> None:
        fac = self.var_c_faction.get()
        labels = [
            f"{e['name']} ({e.get('encounterPoints', '—')} EP · {e['faction']})"
            for e in ENEMIES
            if fac == "All Factions" or e["faction"] == fac
        ]
        self.cb_enemy["values"] = labels
        if labels:
            self.var_c_enemy.set(labels[0])
        self._toggle_spec_picker()

    def _toggle_spec_picker(self) -> None:
        e = ENEMY_BY_LABEL.get(self.var_c_enemy.get())
        if e and e["name"] == "Rebel SpecForce Operative":
            self.spec_row.pack(fill=tk.X, pady=(3, 0), before=self.list_enemies)
        else:
            self.spec_row.pack_forget()

    def _add_custom_pc(self) -> None:
        if len(self._custom_party) >= 6:
            messagebox.showinfo("Party Limit", "Custom parties support up to 6 PCs.")
            return
        self._custom_party.append((self.var_c_sub.get(), int(self.var_c_lvl.get()), self.var_c_app.get()))
        self._refresh_custom_lists()

    def _remove_custom_pc(self) -> None:
        sel = self.list_party.curselection()
        if not sel or len(self._custom_party) <= 1:
            return
        self._custom_party.pop(sel[0])
        self._refresh_custom_lists()

    def _add_custom_enemy(self) -> None:
        e = ENEMY_BY_LABEL.get(self.var_c_enemy.get())
        if not e:
            return
        spec = self.var_c_spec.get() if e["name"] == "Rebel SpecForce Operative" else None
        qty = max(1, min(12, int(self.var_c_qty.get() or 1)))
        self._custom_enemies.append((e["name"], qty, spec))
        self._refresh_custom_lists()

    def _remove_custom_enemy(self) -> None:
        sel = self.list_enemies.curselection()
        if not sel:
            return
        self._custom_enemies.pop(sel[0])
        self._refresh_custom_lists()

    def _refresh_custom_lists(self) -> None:
        self.list_party.delete(0, tk.END)
        for sub, lvl, app in self._custom_party:
            self.list_party.insert(tk.END, f"L{lvl} {sub} ({app})")

        self.list_enemies.delete(0, tk.END)
        for name, qty, spec in self._custom_enemies:
            extra = f" [{spec}]" if spec else ""
            self.list_enemies.insert(tk.END, f"{qty}× {name}{extra}")
        self._update_ep_banner()

    def _update_ep_banner(self) -> None:
        pct = dict(DIFFICULTIES).get(self.var_diff.get(), 100)
        budget = calculate_ep_budget([lvl for _, lvl, _ in self._custom_party], pct)
        ep_map = {e["name"]: e.get("encounterPoints", 0) or 0 for e in ENEMIES}
        spent = sum(ep_map.get(n, 0) * q for n, q, _ in self._custom_enemies)
        self.lbl_ep.configure(text=f"EP: {spent} / {budget}")

    def _show_ai_info(self) -> None:
        win = tk.Toplevel(self)
        win.title("AI Policy Modes")
        win.geometry("560x410")
        win.resizable(True, True)
        win.transient(self)
        win.grab_set()

        text = (
            "Combat Lab AI Policies (from bblab/policy.py & bblab/tactics.py)\n"
            "================================================================\n\n"
            "• basic\n"
            "  Minimal baseline. Holds position if any legal shot exists, ignores\n"
            "  cover/high ground/melee-threat penalties when moving, and skips\n"
            "  tactics.py signature abilities (no pre-turn, post-move, or special\n"
            "  Force/Gadget/faction moves). Still uses weapons, AoE/spread, charges,\n"
            "  reloads, Bacta patches, Steady Aim, and Action Surge.\n\n"
            "• competent  (default)\n"
            "  Full tactics.py usage: class, Force, Gadget, and faction abilities.\n"
            "  Weights cover (+1×), high ground (+3), and avoids shooting while in\n"
            "  melee threat (−5). Adds +3 expected score for finishing blows and +2\n"
            "  for targeting enemies charging or concentrating.\n\n"
            "• cautious\n"
            "  Same abilities and target selection as competent, but doubles the\n"
            "  positioning weight placed on cover (+2× instead of +1×) when moving.\n\n"
            "• coordinated\n"
            "  Same abilities and movement as competent, plus focus-fire priority:\n"
            "  adds +2 to targets already damaged this turn, +2 to targets within\n"
            "  lethal average damage, and +2 to enemy commanders (ST-X Super\n"
            "  Tactical Droid, T-1 Tactical Droid, Rebel Cell Commander).\n\n"
            "Note: PC AI controls PCs (and companions) in every mode. Enemy AI\n"
            "is used separately in 'Custom + Generator' and 'Multi-Encounter Day';\n"
            "'Preset' single-encounter runs apply PC AI to both sides."
        )
        body = ttk.Frame(win, padding=10)
        body.pack(fill=tk.BOTH, expand=True)
        txt = tk.Text(body, wrap=tk.WORD, font=("Segoe UI", 10), relief=tk.FLAT)
        txt.insert("1.0", text)
        txt.configure(state=tk.DISABLED, background=self.cget("background"))
        txt.pack(fill=tk.BOTH, expand=True)
        ttk.Button(body, text="Close", command=win.destroy).pack(anchor="e", pady=(8, 0))

    # ---------------- Multi-Encounter Day Handlers ----------------
    def _sync_day_styles(self) -> None:
        src = self.var_s_source.get()
        if src == "generated":
            self.cb_s_target["values"] = GENERATOR_FACTIONS
            if self.var_s_faction.get() not in GENERATOR_FACTIONS:
                self.var_s_faction.set(GENERATOR_FACTIONS[0])
            styles = list(available_encounter_styles(self.var_s_faction.get()))
            self.cb_s_style["values"] = styles
            if self.var_s_style.get() not in styles:
                self.var_s_style.set("Mixed")
            self.cb_s_style.configure(state="readonly")
            self.cb_s_boss.configure(state="readonly")
        else:
            rosters = list(ROSTERS.keys())
            self.cb_s_target["values"] = rosters
            if self.var_s_faction.get() not in rosters:
                self.var_s_faction.set(rosters[0])
            self.cb_s_style.configure(state=tk.DISABLED)
            self.cb_s_boss.configure(state=tk.DISABLED)

    def _load_day_preset(self, key: str) -> None:
        if key == "4std":
            self._stages = [
                DayStage(source="generated", faction="Clones", difficulty_pct=100, style="Mixed"),
                DayStage(source="generated", faction="Droid Forces", difficulty_pct=100, style="Mixed"),
                DayStage(source="generated", faction="Galactic Empire", difficulty_pct=100, style="Mixed"),
                DayStage(source="generated", faction="Clones", difficulty_pct=100, style="Mixed"),
            ]
        elif key == "sr_boss":
            self._stages = [
                DayStage(source="generated", faction="Droid Forces", difficulty_pct=100, style="Horde"),
                DayStage(source="generated", faction="Criminals", difficulty_pct=100, style="Mixed"),
                DayStage(source="generated", faction="Security Forces", difficulty_pct=100, style="Mixed"),
                DayStage(source="rest", rest_kind="short"),
                DayStage(source="generated", faction="Galactic Empire", difficulty_pct=125, style="Elite", bosses="require"),
            ]
        elif key == "lr_split":
            self._stages = [
                DayStage(source="generated", faction="Beasts", difficulty_pct=100, style="Mixed"),
                DayStage(source="generated", faction="Criminals", difficulty_pct=100, style="Mixed"),
                DayStage(source="rest", rest_kind="long"),
                DayStage(source="generated", faction="Droid Forces", difficulty_pct=100, style="Command Group"),
                DayStage(source="generated", faction="Rebel Alliance", difficulty_pct=125, style="Mixed"),
            ]
        self._refresh_stage_list()

    def _add_stage(self) -> None:
        combat_count = sum(1 for s in self._stages if s.source != "rest")
        if combat_count >= 10:
            messagebox.showinfo("Encounter Limit", "Maximum of 10 combat encounters per day.")
            return
        src = self.var_s_source.get()
        st = DayStage(
            source=src,
            faction=self.var_s_faction.get() if src == "generated" else "Droid Forces",
            difficulty_pct=int(self.var_s_diff.get()),
            style=self.var_s_style.get(),
            bosses=self.var_s_boss.get(),
            roster=self.var_s_faction.get() if src == "preset" else "droids",
            map_name=self.var_map.get(),
            objective=self.var_objective.get(),
            max_rounds=max(1, min(30, int(self.var_max_rounds.get() or 12))),
            surprise=bool(self.var_surprise.get()),
        )
        self._stages.append(st)
        self._refresh_stage_list()

    def _add_rest_stage(self, kind: str) -> None:
        if len(self._stages) >= 18:
            messagebox.showinfo("Sequence Limit", "Maximum of 18 entries in the Day Sequence.")
            return
        self._stages.append(DayStage(source="rest", rest_kind=kind))
        self._refresh_stage_list()

    def _move_stage(self, delta: int) -> None:
        sel = self.list_stages.curselection()
        if not sel:
            return
        i = sel[0]
        j = i + delta
        if 0 <= j < len(self._stages):
            self._stages[i], self._stages[j] = self._stages[j], self._stages[i]
            self._refresh_stage_list()
            self.list_stages.selection_set(j)

    def _remove_stage(self) -> None:
        sel = self.list_stages.curselection()
        if not sel:
            return
        self._stages.pop(sel[0])
        self._refresh_stage_list()

    def _clear_stages(self) -> None:
        self._stages.clear()
        self._refresh_stage_list()

    def _refresh_stage_list(self) -> None:
        self.list_stages.delete(0, tk.END)
        fight_num = 0
        for st in self._stages:
            if st.source == "rest":
                label = "Short Rest" if st.rest_kind == "short" else "Long Rest"
                self.list_stages.insert(tk.END, f"    ── {label} ──")
                continue
            fight_num += 1
            if st.source == "generated":
                boss_tag = f"Boss: {st.bosses}"
                desc = f"Gen: {st.faction} {st.difficulty_pct}% {st.style} [{boss_tag}]"
            else:
                desc = f"Preset: {st.roster}"
            self.list_stages.insert(tk.END, f"{fight_num}. {desc}")

    # ---------------- Running Trials ----------------
    def _start_run(self) -> None:
        if self._worker and self._worker.is_alive():
            return
        tab_idx = self._mode_tabs.index(self._mode_tabs.select())
        trials = max(1, min(500, int(self.var_trials.get() or 1)))
        start_seed = int(self.var_seed.get() or 1)

        if tab_idx == 1 and not self._custom_enemies:
            messagebox.showwarning("Missing Enemies", "Add or generate at least one enemy.")
            return
        if tab_idx == 2 and not any(st.source != "rest" for st in self._stages):
            messagebox.showwarning("Missing Encounters", "Add at least one combat encounter to the Day Sequence.")
            return

        if tab_idx == 2:
            if self.var_d_party.get() == "Use Custom Builder Party":
                day_party = list(self._custom_party)
            else:
                lvl = int(self.var_d_level.get())
                app = self.var_d_approach.get()
                day_party = [(sub, lvl, app) for sub in PARTIES[self.var_d_party.get()]]
        else:
            day_party = []

        cfg = {
            "tab_idx": tab_idx,
            "party": self.var_party.get(),
            "roster": self.var_roster.get(),
            "level": None if self.var_level.get().startswith("Pregen") else int(self.var_level.get()),
            "profile": self.var_profile.get(),
            "approach": self.var_approach.get(),
            "custom_party": list(self._custom_party),
            "custom_enemies": list(self._custom_enemies),
            "day_party": day_party,
            "stages": list(self._stages),
            "map_name": self.var_map.get(),
            "pc_ai": self.var_pc_ai.get(),
            "enemy_ai": self.var_enemy_ai.get(),
            "objective": self.var_objective.get(),
            "max_rounds": max(1, min(30, int(self.var_max_rounds.get() or 12))),
            "surprise": bool(self.var_surprise.get()),
            "ruleset": self.var_ruleset.get(),
            "start_seed": start_seed,
            "trials": trials,
        }

        self._cancel_event.clear()
        self._last_events = []
        self._last_actor_names = {}
        self.btn_run.configure(state=tk.DISABLED)
        self.btn_stop.configure(state=tk.NORMAL)
        self.btn_export_trace.configure(state=tk.DISABLED)
        self.progress.configure(maximum=trials, value=0)

        if tab_idx == 2:
            self._day_routes = []
            self._day_stages = []
            self._day_stage_count = len(cfg["stages"])
            self.btn_export_day_routes.configure(state=tk.DISABLED)
            self.btn_export_day_stages.configure(state=tk.DISABLED)
            for item in self.day_tree.get_children():
                self.day_tree.delete(item)
            self._right_tabs.select(1)
        else:
            self._rows = []
            self.btn_export_csv.configure(state=tk.DISABLED)
            for item in self.tree.get_children():
                self.tree.delete(item)
            self._right_tabs.select(0)

        self.lbl_status.configure(text=f"Starting {trials} trial(s)...")
        self._worker = threading.Thread(target=self._run_worker, args=(cfg,), daemon=True)
        self._worker.start()

    def _stop_run(self) -> None:
        self._cancel_event.set()
        self.lbl_status.configure(text="Stopping after current trial...")

    def _run_worker(self, cfg: dict) -> None:
        t0 = time.perf_counter()
        rows: list[dict] = []
        day_routes: list[dict] = []
        day_stages: list[dict] = []
        last_events: list[dict] = []
        last_actor_names: dict[str, str] = {}
        err: str | None = None

        try:
            total = cfg["trials"]
            workers = min(os.cpu_count() or 1, 8, total) if total >= 8 else 1

            def _record(res: dict) -> None:
                nonlocal last_events, last_actor_names
                if res["events"] is not None:
                    last_events = res["events"]
                    last_actor_names = res["actor_names"] or {}
                elapsed = time.perf_counter() - t0
                if res["kind"] == "day":
                    day_routes.append(res["rs"])
                    day_stages.extend(res["srows"])
                    self.after(0, self._on_progress_day, len(day_routes), total, elapsed)
                else:
                    rows.append(res["row"])
                    self.after(0, self._on_progress, len(rows), total, elapsed, res["row"])

            if workers > 1:
                try:
                    with ProcessPoolExecutor(max_workers=workers) as pool:
                        futs = [pool.submit(_run_single_trial, (cfg, i)) for i in range(total)]
                        for fut in as_completed(futs):
                            if self._cancel_event.is_set():
                                for pending in futs:
                                    pending.cancel()
                                break
                            _record(fut.result())
                except Exception:
                    if not (rows or day_routes):
                        workers = 1
                    else:
                        raise
            if workers == 1:
                for i in range(total):
                    if self._cancel_event.is_set():
                        break
                    _record(_run_single_trial((cfg, i)))

            rows.sort(key=lambda r: r["seed"])
            day_routes.sort(key=lambda r: r["seed"])
            day_stages.sort(key=lambda r: (r["seed"], r["stage"]))
        except Exception as exc:  # noqa: BLE001
            err = f"{type(exc).__name__}: {exc}"

        elapsed = time.perf_counter() - t0
        self.after(
            0,
            self._on_done,
            cfg["tab_idx"],
            rows,
            day_routes,
            day_stages,
            cfg["stages"],
            last_events,
            last_actor_names,
            elapsed,
            err,
            self._cancel_event.is_set(),
        )

    def _on_progress(self, done: int, total: int, elapsed: float, row: dict) -> None:
        self.progress.configure(value=done)
        self.lbl_status.configure(text=f"Running {done}/{total} trials · {elapsed:.1f}s elapsed")
        self._insert_row(row)

    def _on_progress_day(self, done: int, total: int, elapsed: float) -> None:
        self.progress.configure(value=done)
        self.lbl_status.configure(text=f"Running day {done}/{total} · {elapsed:.1f}s elapsed")

    def _on_done(self, tab_idx: int, rows, day_routes, day_stages, stages_meta, last_events, last_actor_names, elapsed: float, err, cancelled: bool) -> None:
        self._last_events = last_events
        self._last_actor_names = last_actor_names
        self.btn_run.configure(state=tk.NORMAL)
        self.btn_stop.configure(state=tk.DISABLED)

        if err:
            self.lbl_status.configure(text=f"Error: {err}")
            messagebox.showerror("Simulation Error", err)
            return

        if tab_idx == 2:
            self._day_routes = day_routes
            self._day_stages = day_stages
            if day_routes:
                self.btn_export_day_routes.configure(state=tk.NORMAL)
                self.btn_export_day_stages.configure(state=tk.NORMAL)
                self._update_day_summary(day_routes, day_stages, stages_meta)
                self._populate_day_breakdown_seeds(day_routes, day_stages)
            count = len(day_routes)
        else:
            self._rows = rows
            if rows:
                self.btn_export_csv.configure(state=tk.NORMAL)
                self._update_summary(rows)
            count = len(rows)

        if last_events:
            self.btn_export_trace.configure(state=tk.NORMAL)
            kinds = ["ALL"] + sorted({ev["kind"] for ev in last_events})
            self.cb_trace_filter["values"] = kinds
            self.var_trace_filter.set("ALL")
            actors = ["ALL"] + sorted({self._actor_label(ev["actor"], last_actor_names) for ev in last_events})
            self.cb_trace_actor["values"] = actors
            self.var_trace_actor.set("ALL")
            self._render_trace()

        tag = "Cancelled" if cancelled else "Done"
        self.lbl_status.configure(text=f"{tag}: {count} run(s) in {elapsed:.2f}s")

    def _insert_row(self, r: dict) -> None:
        self.tree.insert(
            "",
            tk.END,
            values=(
                r["seed"], r["outcome"], r["rounds"], f"{r['hp_remaining']}/{r['hp_max']}",
                r["downed"], r["deaths"], r["attacks"], r["hp_damage_to_enemies"],
                r["hp_damage_to_pcs"], r["healing"], r["deflections"],
            ),
        )

    def _update_summary(self, rows: list[dict]) -> None:
        n = len(rows)
        wins = sum(r["outcome"] == "success" for r in rows)
        downs = sum(bool(r["any_down"]) for r in rows)
        deaths = sum(r["deaths"] > 0 for r in rows)
        avg_rds = sum(r["rounds"] for r in rows) / n
        hp_pct = sum((r["hp_remaining"] / r["hp_max"] * 100) if r["hp_max"] else 0 for r in rows) / n
        ep = rows[0].get("ep", "—")
        budget = rows[0].get("ep_budget")
        self._kpis["completion"].configure(text=f"{wins / n * 100:.1f}%")
        self._kpis["down"].configure(text=f"{downs / n * 100:.1f}%")
        self._kpis["death"].configure(text=f"{deaths / n * 100:.1f}%")
        self._kpis["rounds"].configure(text=f"{avg_rds:.1f}")
        self._kpis["hp"].configure(text=f"{hp_pct:.1f}%")
        self._kpis["ep"].configure(text=f"{ep}/{budget}" if budget is not None else str(ep))
        self.lbl_summary_note.configure(text=f"Ruleset: {rows[0].get('ruleset', '—')} · {n} run(s)")

    def _update_day_summary(self, routes: list[dict], stages: list[dict], stages_meta: list[DayStage] | None = None) -> None:
        meta_list = stages_meta if stages_meta is not None else self._stages
        seq_count = len(meta_list) if meta_list else self._day_stage_count
        combat_count = sum(1 for m in meta_list if m.source != "rest") if meta_list else seq_count
        n = len(routes)
        cleared_all = sum(r["completed_all"] for r in routes)
        avg_cleared = sum(r["stages_cleared"] for r in routes) / n
        downs = sum(r["any_down"] for r in routes)
        deaths = sum(r["any_death"] for r in routes)
        final_hp = sum(r["final_hp_pct"] for r in routes) / n
        tot_rds = sum(r["total_rounds"] for r in routes) / n

        self._day_kpis["cleared"].configure(text=f"{cleared_all / n * 100:.1f}%")
        self._day_kpis["stages"].configure(text=f"{avg_cleared:.2f} / {combat_count}")
        self._day_kpis["down"].configure(text=f"{downs / n * 100:.1f}%")
        self._day_kpis["death"].configure(text=f"{deaths / n * 100:.1f}%")
        self._day_kpis["hp"].configure(text=f"{final_hp:.1f}%")
        self._day_kpis["rounds"].configure(text=f"{tot_rds:.1f}")

        # Group stage outcomes carrying forward final state of stopped routes.
        by_seed: dict[int, list[dict]] = {}
        for sr in stages:
            by_seed.setdefault(sr["seed"], []).append(sr)

        for item in self.day_tree.get_children():
            self.day_tree.delete(item)

        fight_num = 0
        for s_idx in range(1, seq_count + 1):
            st_meta = meta_list[s_idx - 1]
            is_rest = st_meta.source == "rest"
            if not is_rest:
                fight_num += 1
            cleared = downs_s = deaths_s = 0
            hp_sum = fp_sum = ec_sum = bacta_sum = hd_sum = ep_sum = rds_sum = 0.0
            ep_cnt = rds_cnt = 0
            for r in routes:
                seq = by_seed.get(r["seed"], [])
                exact = next((x for x in seq if x["stage"] == s_idx), None)
                state = exact if exact is not None else seq[-1]
                if not is_rest and exact is not None:
                    if exact["outcome"] == "success":
                        cleared += 1
                    ep_sum += exact["ep"]
                    ep_cnt += 1
                    rds_sum += exact["rounds"]
                    rds_cnt += 1
                if any(x["any_down"] for x in seq if x["stage"] <= s_idx and x["source"] != "rest"):
                    downs_s += 1
                if state["deaths"] > 0:
                    deaths_s += 1
                hp_sum += state["hp_pct"]
                fp_sum += state["fp_remaining"]
                ec_sum += state["ec_remaining"]
                bacta_sum += state["bacta_remaining"]
                hd_sum += state["hit_dice_remaining"]

            if is_rest:
                rest_label = "Short Rest" if st_meta.rest_kind == "short" else "Long Rest"
                self.day_tree.insert(
                    "",
                    tk.END,
                    values=(
                        "R",
                        f"— {rest_label} —",
                        st_meta.rest_kind,
                        "—",
                        "—",
                        f"{downs_s / n * 100:.1f}%",
                        f"{deaths_s / n * 100:.1f}%",
                        f"{hp_sum / n:.1f}%",
                        f"{fp_sum / n:.1f}",
                        f"{ec_sum / n:.1f}",
                        f"{bacta_sum / n:.1f}",
                        f"{hd_sum / n:.1f}",
                        "—",
                    ),
                )
            else:
                src_label = f"{st_meta.faction} {st_meta.difficulty_pct}%" if st_meta.source == "generated" else st_meta.roster
                self.day_tree.insert(
                    "",
                    tk.END,
                    values=(
                        fight_num,
                        src_label,
                        st_meta.rest_before if st_meta.rest_before != "none" else "—",
                        f"{ep_sum / ep_cnt:.0f}" if ep_cnt else "—",
                        f"{cleared / n * 100:.1f}%",
                        f"{downs_s / n * 100:.1f}%",
                        f"{deaths_s / n * 100:.1f}%",
                        f"{hp_sum / n:.1f}%",
                        f"{fp_sum / n:.1f}",
                        f"{ec_sum / n:.1f}",
                        f"{bacta_sum / n:.1f}",
                        f"{hd_sum / n:.1f}",
                        f"{rds_sum / rds_cnt:.1f}" if rds_cnt else "—",
                    ),
                )

    def _sort_tree(self, col: str) -> None:
        rev = self._sort_reverse.get(col, False)
        self._sort_reverse[col] = not rev
        items = [(self.tree.set(k, col), k) for k in self.tree.get_children("")]

        def key_fn(pair):
            v = pair[0].split("/")[0]
            try:
                return (0, float(v))
            except ValueError:
                return (1, v)

        items.sort(key=key_fn, reverse=rev)
        for idx, (_, k) in enumerate(items):
            self.tree.move(k, "", idx)

    def _actor_label(self, uid: str, name_map: dict[str, str]) -> str:
        name = name_map.get(uid)
        return f"{name} ({uid})" if name else uid

    def _format_turn_lines(self, events: list[dict], name_map: dict[str, str], compact: bool = True, actor_flt: str = "ALL", kind_flt: str = "ALL") -> list[str]:
        skip_kinds = {"spend", "turn_end", "effect_expired"} if compact else set()
        out: list[str] = []
        cur_round = None
        i = 0
        n = len(events)
        while i < n:
            ev = events[i]
            i += 1
            kind = ev["kind"]
            if kind in skip_kinds:
                continue
            alabel = self._actor_label(ev["actor"], name_map)
            if actor_flt != "ALL" and alabel != actor_flt:
                continue
            if kind_flt != "ALL" and kind != kind_flt:
                continue
            rd = ev["round"]
            if rd != cur_round:
                cur_round = rd
                out.append(f"\n=== ROUND {rd} ===")
            d = ev["data"]
            if kind == "move":
                steps = 1
                last_pos = d.get("position") or d.get("to") or d.get("pos") or ""
                forced = bool(d.get("forced"))
                while compact and i < n and events[i]["kind"] == "move" and events[i]["actor"] == ev["actor"] and events[i]["round"] == rd and bool(events[i]["data"].get("forced")) == forced:
                    last_pos = events[i]["data"].get("position") or events[i]["data"].get("to") or last_pos
                    steps += 1
                    i += 1
                tag = " (forced)" if forced else ""
                dist_txt = f" ({steps * 5}ft)" if steps > 1 else ""
                out.append(f"  • Move{tag}: {alabel} → {last_pos}{dist_txt}")
                continue
            if kind == "turn_start":
                out.append(f"[Turn {d.get('turn', '')}] {alabel}")
            elif kind == "attack":
                tgt = self._actor_label(d.get("target", "?"), name_map)
                verdict = "CRIT!" if d.get("critical") else "HIT" if d.get("hit") else "miss"
                out.append(f"  • Attack: {alabel} → {tgt} ({d.get('weapon', '?')}) nat {d.get('natural')} total {d.get('total')} cov {d.get('cover', 0)} → {verdict}")
            elif kind == "damage":
                out.append(f"    ↳ {alabel} takes {d.get('amount', d.get('hp', '?'))} dmg" + (f" (HP→{d['hp']})" if "hp" in d else ""))
            elif kind == "ability":
                tgt = f" → {self._actor_label(d['target'], name_map)}" if d.get("target") else ""
                out.append(f"  • Ability: {alabel} uses {d.get('name', '?')}{tgt}")
            elif kind == "effect":
                out.append(f"    ↳ Condition on {alabel}: {d.get('effect', '?')}")
            elif kind == "heal":
                out.append(f"  • Heal: {alabel} +{d.get('amount', '?')} HP")
            elif kind == "reaction":
                out.append(f"  • Reaction used: {alabel}")
            elif kind == "turn_skipped":
                out.append(f"  • Skipped turn: {alabel} ({d.get('reason', '')})")
            elif kind in ("down", "death", "ko"):
                out.append(f"  ★ {kind.upper()}: {alabel}")
            elif kind == "deflect":
                out.append(f"    ↳ {alabel} deflects!")
            elif kind == "burning_tick":
                out.append(f"  • Burning: {alabel} takes {d.get('damage', '?')} fire dmg")
            elif kind == "grab_released":
                tgt = self._actor_label(d.get("target", "?"), name_map)
                out.append(f"  • Grab released: {alabel} / {tgt} ({d.get('reason', '')})")
            else:
                out.append(f"  • {kind}: {alabel} {json.dumps(d)}")
        return out

    def _populate_day_breakdown_seeds(self, routes: list[dict], stages: list[dict]) -> None:
        self._breakdown_seed_map = {}
        labels = []
        for r in routes:
            lbl = f"Seed {r['seed']} · {r['stages_cleared']}/{r['stages_configured']} cleared · {r['final_hp_pct']:.0f}% HP"
            labels.append(lbl)
            self._breakdown_seed_map[lbl] = r["seed"]
        self.cb_bd_seed["values"] = labels
        if labels:
            self.var_bd_seed.set(labels[0])
            self._render_day_breakdown_seed()

    def _render_day_breakdown_seed(self) -> None:
        seed = self._breakdown_seed_map.get(self.var_bd_seed.get())
        for item in self.bd_tree.get_children():
            self.bd_tree.delete(item)
        if seed is None:
            return
        self._breakdown_stages = [sr for sr in self._day_stages if sr["seed"] == seed]
        fight_num = 0
        first_id = None
        for idx, sr in enumerate(self._breakdown_stages):
            if sr["source"] == "rest":
                stg_lbl = "R"
                src = sr["faction_or_roster"]
                ep_txt = "—"
                comp_txt = sr.get("notes") or f"Rest applied: {sr['rest_before']}"
                rds_txt = "—"
            else:
                fight_num += 1
                stg_lbl = str(fight_num)
                src = f"{sr['faction_or_roster']} {sr['difficulty_pct']}%"
                ep_txt = f"{sr['ep']}/{sr['ep_budget']}"
                comp_txt = sr.get("roster_summary", "")
                rds_txt = str(sr["rounds"])
            iid = self.bd_tree.insert(
                "",
                tk.END,
                iid=str(idx),
                values=(
                    stg_lbl, src, ep_txt, comp_txt, sr["outcome"], rds_txt,
                    f"{sr['hp_remaining']}/{sr['hp_max']}",
                    sr["downed"], sr["deaths"],
                    sr["fp_remaining"], sr["ec_remaining"],
                    sr["bacta_remaining"], sr["supplies_remaining"],
                ),
            )
            if first_id is None and sr["source"] != "rest":
                first_id = iid
        if first_id is not None:
            self.bd_tree.selection_set(first_id)
            self._sync_bd_filters_and_render(int(first_id))

    def _on_bd_select(self) -> None:
        sel = self.bd_tree.selection()
        if not sel:
            self._render_bd_log()
            return
        self._sync_bd_filters_and_render(int(sel[0]))

    def _sync_bd_filters_and_render(self, idx: int) -> None:
        sr = self._breakdown_stages[idx]
        events = sr.get("_events", [])
        nmap = sr.get("_actor_names", {})
        self.cb_bd_actor["values"] = ["ALL"] + sorted({self._actor_label(ev["actor"], nmap) for ev in events})
        self.var_bd_actor.set("ALL")
        self.cb_bd_kind["values"] = ["ALL"] + sorted({ev["kind"] for ev in events})
        self.var_bd_kind.set("ALL")
        self._render_bd_log()

    def _render_bd_log(self) -> None:
        sel = self.bd_tree.selection()
        self.txt_bd_log.configure(state=tk.NORMAL)
        self.txt_bd_log.delete("1.0", tk.END)
        if not sel:
            self.txt_bd_log.configure(state=tk.DISABLED)
            return
        idx = int(sel[0])
        sr = self._breakdown_stages[idx]
        if sr["source"] == "rest":
            self.txt_bd_log.insert(
                tk.END,
                f"=== {sr['faction_or_roster'].upper()} ===\n"
                f"Status: {sr['rest_before']}\n"
                f"HP after rest: {sr['hp_remaining']}/{sr['hp_max']} ({sr['hp_pct']:.1f}%)\n"
                f"FP: {sr['fp_remaining']} | EC: {sr['ec_remaining']} | Energy: {sr['energy_remaining']} | "
                f"Bacta: {sr['bacta_remaining']} | Supplies: {sr['supplies_remaining']} | Exhaustion: {sr['exhaustion_total']}\n"
                + (f"Note: {sr['notes']}\n" if sr.get("notes") else ""),
            )
            self.txt_bd_log.configure(state=tk.DISABLED)
            return
        events = sr.get("_events", [])
        nmap = sr.get("_actor_names", {})
        header = (
            f"=== FIGHT: {sr['faction_or_roster']} {sr['difficulty_pct']}% · EP {sr['ep']}/{sr['ep_budget']} ===\n"
            f"Composition: {sr.get('roster_summary', '—')}\n"
            f"Outcome: {sr['outcome']} in {sr['rounds']} round(s) · HP {sr['hp_remaining']}/{sr['hp_max']} · "
            f"Downs: {sr['downed']} · Deaths: {sr['deaths']}\n"
            f"Post-fight: FP {sr['fp_remaining']} | EC {sr['ec_remaining']} | Bacta {sr['bacta_remaining']} | Supplies {sr['supplies_remaining']}\n"
        )
        self.txt_bd_log.insert(tk.END, header)
        if not events:
            self.txt_bd_log.insert(tk.END, "\n(Turn-by-turn events are recorded for the first 25 + last run when Trials > 50.)\n")
        else:
            lines = self._format_turn_lines(
                events, nmap,
                compact=self.var_bd_compact.get(),
                actor_flt=self.var_bd_actor.get(),
                kind_flt=self.var_bd_kind.get(),
            )
            self.txt_bd_log.insert(tk.END, "\n".join(lines) + "\n")
        self.txt_bd_log.configure(state=tk.DISABLED)

    def _render_trace(self) -> None:
        flt = self.var_trace_filter.get()
        aflt = self.var_trace_actor.get()
        self.txt_trace.configure(state=tk.NORMAL)
        self.txt_trace.delete("1.0", tk.END)
        if self.var_trace_readable.get():
            lines = self._format_turn_lines(self._last_events, self._last_actor_names, compact=True, actor_flt=aflt, kind_flt=flt)
            self.txt_trace.insert(tk.END, "\n".join(lines) + ("\n" if lines else ""))
        else:
            for ev in self._last_events:
                if flt != "ALL" and ev["kind"] != flt:
                    continue
                if aflt != "ALL" and self._actor_label(ev["actor"], self._last_actor_names) != aflt:
                    continue
                self.txt_trace.insert(
                    tk.END,
                    f"R{ev['round']:>2} | {ev['actor']:<8} | {ev['kind']:<18} | {json.dumps(ev['data'])}\n",
                )
        self.txt_trace.configure(state=tk.DISABLED)

    def _write_csv(self, rows: list[dict], default_name: str) -> None:
        if not rows:
            return
        clean_rows = [{k: v for k, v in r.items() if not k.startswith("_")} for r in rows]
        path = filedialog.asksaveasfilename(defaultextension=".csv", filetypes=[("CSV files", "*.csv")], initialfile=default_name)
        if not path:
            return
        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(clean_rows[0].keys()))
            writer.writeheader()
            writer.writerows(clean_rows)
        messagebox.showinfo("Exported", f"Saved {len(clean_rows)} row(s) to:\n{path}")

    def _export_csv(self) -> None:
        self._write_csv(self._rows, "combat_lab_trials.csv")

    def _export_day_routes(self) -> None:
        self._write_csv(self._day_routes, "combat_lab_day_routes.csv")

    def _export_day_stages(self) -> None:
        self._write_csv(self._day_stages, "combat_lab_day_stages.csv")

    def _export_trace(self) -> None:
        if not self._last_events:
            return
        path = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("JSON files", "*.json")], initialfile="last_trial_trace.json")
        if not path:
            return
        Path(path).write_text(json.dumps(self._last_events, indent=2), encoding="utf-8")
        messagebox.showinfo("Exported", f"Saved {len(self._last_events)} trace events to:\n{path}")


def main() -> None:
    app = CombatLabApp()
    app.mainloop()


if __name__ == "__main__":
    main()
