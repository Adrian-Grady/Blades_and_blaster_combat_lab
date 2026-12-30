"""
Blades & Blasters — Combat Lab Desktop GUI (Tkinter / pure Python stdlib).

Run from C:\\Users\\adria\\source\\SWRPG\\B&BCombatLab:
    python combat_lab_gui.py
"""
from __future__ import annotations

import csv
import json
import sys
import threading
import time
import tkinter as tk
from dataclasses import asdict
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

ENGINE_DIR = Path(__file__).resolve().parent / "alpha4_engine"
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))

from bblab.catalogue import ENEMIES  # noqa: E402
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
RULESETS = ["v0.3.85", "v0.3.30"]
DIFFICULTIES = [
    ("Easy (50%)", 50),
    ("Moderate (75%)", 75),
    ("Standard (100%)", 100),
    ("Hard (125%)", 125),
    ("Severe (150%)", 150),
    ("Overwhelming (200%)", 200),
]

SUBCLASSES = sorted({sub for group in PARTIES.values() for sub in group})
FACTIONS = ["All Factions"] + sorted({e["faction"] for e in ENEMIES})
ENEMY_BY_LABEL = {
    f"{e['name']} ({e.get('encounterPoints', '—')} EP · {e['faction']})": e for e in ENEMIES
}
SPECS_FOR_SPECFORCE = ["Infiltrator", "Sniper", "Demolitionist", "Commander"]


class CombatLabApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("Blades & Blasters — Combat Lab (v0.3.85)")
        self.geometry("1260x800")
        self.minsize(1020, 680)

        self._style = ttk.Style(self)
        try:
            self._style.theme_use("vista" if "vista" in self._style.theme_names() else "clam")
        except tk.TclError:
            pass

        self._cancel_event = threading.Event()
        self._worker: threading.Thread | None = None
        self._rows: list[dict] = []
        self._last_events: list[dict] = []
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

        self._build_ui()
        self._refresh_custom_lists()
        self._refresh_enemy_picker()

    def _build_ui(self) -> None:
        # Outer split pane
        paned = ttk.Panedwindow(self, orient=tk.HORIZONTAL)
        paned.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)

        left = ttk.Frame(paned, width=410)
        right = ttk.Frame(paned)
        paned.add(left, weight=0)
        paned.add(right, weight=1)

        # ---------------- LEFT: Scenario controls ----------------
        self._mode_tabs = ttk.Notebook(left)
        self._mode_tabs.pack(fill=tk.BOTH, expand=True)

        preset_tab = ttk.Frame(self._mode_tabs, padding=10)
        custom_tab = ttk.Frame(self._mode_tabs, padding=8)
        self._mode_tabs.add(preset_tab, text="Preset Scenario")
        self._mode_tabs.add(custom_tab, text="Custom Builder")

        self._build_preset_tab(preset_tab)
        self._build_custom_tab(custom_tab)

        # Shared combat settings
        shared = ttk.LabelFrame(left, text="Combat Settings", padding=8)
        shared.pack(fill=tk.X, pady=(8, 0))

        self.var_ruleset = tk.StringVar(value="v0.3.85")
        self.var_map = tk.StringVar(value="cover")
        self.var_pc_ai = tk.StringVar(value="competent")
        self.var_enemy_ai = tk.StringVar(value="competent")
        self.var_objective = tk.StringVar(value="clear")
        self.var_max_rounds = tk.IntVar(value=12)
        self.var_seed = tk.IntVar(value=1)
        self.var_trials = tk.IntVar(value=10)
        self.var_surprise = tk.BooleanVar(value=False)

        self._add_combo(shared, 0, 0, "Ruleset:", self.var_ruleset, RULESETS)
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
        ttk.Checkbutton(shared, text="PCs start Surprised", variable=self.var_surprise).grid(row=4, column=0, columnspan=4, sticky="w", pady=(4, 0))
        shared.columnconfigure(1, weight=1)
        shared.columnconfigure(3, weight=1)

        # Run / Cancel + Progress
        actions = ttk.Frame(left)
        actions.pack(fill=tk.X, pady=(8, 0))
        self.btn_run = ttk.Button(actions, text="Run Trials", command=self._start_run)
        self.btn_run.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 4))
        self.btn_stop = ttk.Button(actions, text="Stop", command=self._stop_run, state=tk.DISABLED)
        self.btn_stop.pack(side=tk.LEFT)

        self.progress = ttk.Progressbar(left, mode="determinate")
        self.progress.pack(fill=tk.X, pady=(6, 2))
        self.lbl_status = ttk.Label(left, text="Ready (Goal A · v0.3.85 rules baseline, 70 enemies / 8 factions)")
        self.lbl_status.pack(anchor="w")

        # ---------------- RIGHT: Results & Trace ----------------
        self._right_tabs = ttk.Notebook(right)
        self._right_tabs.pack(fill=tk.BOTH, expand=True)

        results_tab = ttk.Frame(self._right_tabs, padding=8)
        trace_tab = ttk.Frame(self._right_tabs, padding=8)
        notes_tab = ttk.Frame(self._right_tabs, padding=12)
        self._right_tabs.add(results_tab, text="Summary & Trials")
        self._right_tabs.add(trace_tab, text="Last Trial Event Trace")
        self._right_tabs.add(notes_tab, text="Rules Baseline (Goal A)")

        self._build_results_tab(results_tab)
        self._build_trace_tab(trace_tab)
        self._build_notes_tab(notes_tab)

    def _add_combo(self, parent, row, col, label, var, values):
        ttk.Label(parent, text=label).grid(row=row, column=col, sticky="w", padx=(8 if col else 0, 2), pady=2)
        cb = ttk.Combobox(parent, textvariable=var, values=values, state="readonly", width=13)
        cb.grid(row=row, column=col + 1, sticky="ew", pady=2)
        return cb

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
            "legacy_rosters.csv (clones, droids, imperials, rebels)."
        )
        ttk.Label(parent, text=note, foreground="#555555", justify=tk.LEFT).grid(row=5, column=0, columnspan=2, sticky="w", pady=(10, 0))
        parent.columnconfigure(1, weight=1)

    def _build_custom_tab(self, parent: ttk.Frame) -> None:
        # EP budget header
        ep_bar = ttk.Frame(parent)
        ep_bar.pack(fill=tk.X, pady=(0, 6))
        self.var_diff = tk.StringVar(value="Standard (100%)")
        ttk.Combobox(ep_bar, textvariable=self.var_diff, values=[d[0] for d in DIFFICULTIES], state="readonly", width=18).pack(side=tk.LEFT)
        self.var_diff.trace_add("write", lambda *_: self._update_ep_banner())
        self.lbl_ep = ttk.Label(ep_bar, text="EP: — / —", font=("Segoe UI", 9, "bold"))
        self.lbl_ep.pack(side=tk.RIGHT)

        # Party builder
        pbox = ttk.LabelFrame(parent, text="Custom Party (1–6 PCs)", padding=5)
        pbox.pack(fill=tk.BOTH, expand=True, pady=(0, 6))
        p_ctrl = ttk.Frame(pbox)
        p_ctrl.pack(fill=tk.X)
        self.var_c_sub = tk.StringVar(value=SUBCLASSES[0])
        self.var_c_lvl = tk.IntVar(value=5)
        self.var_c_app = tk.StringVar(value="generalist")
        ttk.Combobox(p_ctrl, textvariable=self.var_c_sub, values=SUBCLASSES, state="readonly", width=13).pack(side=tk.LEFT, padx=(0, 3))
        ttk.Combobox(p_ctrl, textvariable=self.var_c_lvl, values=LEVELS, state="readonly", width=4).pack(side=tk.LEFT, padx=(0, 3))
        ttk.Combobox(p_ctrl, textvariable=self.var_c_app, values=APPROACHES, state="readonly", width=10).pack(side=tk.LEFT, padx=(0, 3))
        ttk.Button(p_ctrl, text="+", width=3, command=self._add_custom_pc).pack(side=tk.LEFT)
        ttk.Button(p_ctrl, text="−", width=3, command=self._remove_custom_pc).pack(side=tk.LEFT, padx=(2, 0))

        self.list_party = tk.Listbox(pbox, height=5)
        self.list_party.pack(fill=tk.BOTH, expand=True, pady=(4, 0))

        # Enemy builder
        ebox = ttk.LabelFrame(parent, text="Custom Enemies (all 70 v0.3.85 units)", padding=5)
        ebox.pack(fill=tk.BOTH, expand=True)
        e_filter = ttk.Frame(ebox)
        e_filter.pack(fill=tk.X)
        self.var_c_faction = tk.StringVar(value="All Factions")
        cb_fac = ttk.Combobox(e_filter, textvariable=self.var_c_faction, values=FACTIONS, state="readonly", width=16)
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

        self.list_enemies = tk.Listbox(ebox, height=5)
        self.list_enemies.pack(fill=tk.BOTH, expand=True, pady=(4, 0))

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
            "seed": "Seed",
            "outcome": "Outcome",
            "rounds": "Rds",
            "hp": "HP Left",
            "downed": "Downs",
            "deaths": "Deaths",
            "attacks": "Atks",
            "dmg_out": "Dmg→Foe",
            "dmg_in": "Dmg→PC",
            "healing": "Heal",
            "deflects": "Defl",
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

    def _build_trace_tab(self, parent: ttk.Frame) -> None:
        top = ttk.Frame(parent)
        top.pack(fill=tk.X, pady=(0, 6))
        ttk.Label(top, text="Filter event kind:").pack(side=tk.LEFT)
        self.var_trace_filter = tk.StringVar(value="ALL")
        self.cb_trace_filter = ttk.Combobox(top, textvariable=self.var_trace_filter, values=["ALL"], state="readonly", width=22)
        self.cb_trace_filter.pack(side=tk.LEFT, padx=(6, 0))
        self.cb_trace_filter.bind("<<ComboboxSelected>>", lambda _e: self._render_trace())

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
        text = (
            "Goal A — v0.3.85 Rules Baseline (EP / Balance Sanity-Checks)\n"
            "=============================================================\n\n"
            "• Full v0.3.85 enemy snapshot: 70 enemies across all 8 factions\n"
            "  (added 29 Beasts, Criminals, and Security Forces enemies).\n"
            "  Historical v0.3.30 data files remain untouched.\n"
            "• Canonical v0.3.31 EP formula: 5*L + 0.25*max(0, L-5)*(L-18)\n"
            "  with difficulty multiplier applied before rounding down.\n"
            "• v0.3.43 Disoriented: move willingly OR take an Action (not both);\n"
            "  no Bonus Actions or Reactions; forced movement unaffected.\n"
            "• v0.3.43 Unrelenting: clears Stunned only (not Confused).\n"
            "• v0.3.45 Beast trait: at <= half HP, -2 AC, +2 attack, +2 damage.\n"
            "• v0.3.46 Dirty Fighter: +2 damage vs targets with a negative condition.\n"
            "• v0.3.63 Defense style: +1 AC only with physical Cover vs attacker.\n"
            "• v0.3.63 Combined Arsenal: +2 Gadget DC after weapon damage same turn.\n"
            "• Ruleset switcher: pick 'v0.3.30' to compare directly against Alpha 4.\n\n"
            "Known boundaries (diagnostic tool, not a certified table oracle):\n"
            "• Advanced talents, gadgets, Force clauses, vehicles, stealth search,\n"
            "  and morale/withdrawal remain partial or heuristic.\n"
            "• Use these runs to spot outliers and compare changes across seeds,\n"
            "  not as exact real-table survival probabilities."
        )
        lbl = tk.Text(parent, wrap=tk.WORD, font=("Segoe UI", 10), relief=tk.FLAT, height=22)
        lbl.insert("1.0", text)
        lbl.configure(state=tk.DISABLED, background=self.cget("background"))
        lbl.pack(fill=tk.BOTH, expand=True)

    # ---------------- Custom builder handlers ----------------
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
        if not sel:
            return
        if len(self._custom_party) <= 1:
            messagebox.showinfo("Party Limit", "Keep at least 1 PC in the party.")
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

    # ---------------- Running trials in background thread ----------------
    def _start_run(self) -> None:
        if self._worker and self._worker.is_alive():
            return
        is_custom = self._mode_tabs.index(self._mode_tabs.select()) == 1
        if is_custom and not self._custom_enemies:
            messagebox.showwarning("Missing Enemies", "Add at least one enemy in the Custom Builder.")
            return

        trials = max(1, min(500, int(self.var_trials.get() or 1)))
        start_seed = int(self.var_seed.get() or 1)
        cfg = {
            "is_custom": is_custom,
            "party": self.var_party.get(),
            "roster": self.var_roster.get(),
            "level": None if self.var_level.get().startswith("Pregen") else int(self.var_level.get()),
            "profile": self.var_profile.get(),
            "approach": self.var_approach.get(),
            "custom_party": list(self._custom_party),
            "custom_enemies": list(self._custom_enemies),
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
        self._rows = []
        self._last_events = []
        for item in self.tree.get_children():
            self.tree.delete(item)
        self.btn_run.configure(state=tk.DISABLED)
        self.btn_stop.configure(state=tk.NORMAL)
        self.btn_export_csv.configure(state=tk.DISABLED)
        self.btn_export_trace.configure(state=tk.DISABLED)
        self.progress.configure(maximum=trials, value=0)
        self.lbl_status.configure(text=f"Starting {trials} trial(s)...")

        self._worker = threading.Thread(target=self._run_worker, args=(cfg,), daemon=True)
        self._worker.start()

    def _stop_run(self) -> None:
        self._cancel_event.set()
        self.lbl_status.configure(text="Stopping after current trial...")

    def _run_worker(self, cfg: dict) -> None:
        t0 = time.perf_counter()
        rows: list[dict] = []
        last_events: list[dict] = []
        err: str | None = None

        try:
            for i in range(cfg["trials"]):
                if self._cancel_event.is_set():
                    break
                seed = cfg["start_seed"] + i
                want_trace = i == cfg["trials"] - 1
                if cfg["is_custom"]:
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
                else:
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
                rows.append(row)
                if want_trace:
                    last_events = [asdict(ev) for ev in eng.events]
                elapsed = time.perf_counter() - t0
                self.after(0, self._on_progress, len(rows), cfg["trials"], elapsed, row)
        except Exception as exc:  # noqa: BLE001
            err = f"{type(exc).__name__}: {exc}"

        elapsed = time.perf_counter() - t0
        self.after(0, self._on_done, rows, last_events, elapsed, err, self._cancel_event.is_set())

    def _on_progress(self, done: int, total: int, elapsed: float, row: dict) -> None:
        self.progress.configure(value=done)
        self.lbl_status.configure(text=f"Running {done}/{total} trials · {elapsed:.1f}s elapsed")
        self._insert_row(row)

    def _on_done(self, rows: list[dict], last_events: list[dict], elapsed: float, err: str | None, cancelled: bool) -> None:
        self._rows = rows
        self._last_events = last_events
        self.btn_run.configure(state=tk.NORMAL)
        self.btn_stop.configure(state=tk.DISABLED)

        if err:
            self.lbl_status.configure(text=f"Error: {err}")
            messagebox.showerror("Simulation Error", err)
            return

        if rows:
            self.btn_export_csv.configure(state=tk.NORMAL)
            self._update_summary(rows)
        if last_events:
            self.btn_export_trace.configure(state=tk.NORMAL)
            kinds = ["ALL"] + sorted({ev["kind"] for ev in last_events})
            self.cb_trace_filter["values"] = kinds
            self.var_trace_filter.set("ALL")
            self._render_trace()

        tag = "Cancelled" if cancelled else "Done"
        self.lbl_status.configure(text=f"{tag}: {len(rows)} trial(s) in {elapsed:.2f}s")

    def _insert_row(self, r: dict) -> None:
        self.tree.insert(
            "",
            tk.END,
            values=(
                r["seed"],
                r["outcome"],
                r["rounds"],
                f"{r['hp_remaining']}/{r['hp_max']}",
                r["downed"],
                r["deaths"],
                r["attacks"],
                r["hp_damage_to_enemies"],
                r["hp_damage_to_pcs"],
                r["healing"],
                r["deflections"],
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

    def _render_trace(self) -> None:
        flt = self.var_trace_filter.get()
        self.txt_trace.configure(state=tk.NORMAL)
        self.txt_trace.delete("1.0", tk.END)
        for ev in self._last_events:
            if flt != "ALL" and ev["kind"] != flt:
                continue
            self.txt_trace.insert(
                tk.END,
                f"R{ev['round']:>2} | {ev['actor']:<8} | {ev['kind']:<18} | {json.dumps(ev['data'])}\n",
            )
        self.txt_trace.configure(state=tk.DISABLED)

    def _export_csv(self) -> None:
        if not self._rows:
            return
        path = filedialog.asksaveasfilename(defaultextension=".csv", filetypes=[("CSV files", "*.csv")], initialfile="combat_lab_trials.csv")
        if not path:
            return
        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(self._rows[0].keys()))
            writer.writeheader()
            writer.writerows(self._rows)
        messagebox.showinfo("Exported", f"Saved {len(self._rows)} trials to:\n{path}")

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
