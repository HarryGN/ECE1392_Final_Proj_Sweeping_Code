"""
Re-run simulation then dump all DC/AC/tran values.
"""
from __future__ import annotations
from pathlib import Path
from skillbridge import Workspace
import json, numpy as np

ROOT = Path(r"d:/ECE1392/Final_Proj")
OUT  = ROOT / "rerun_dump.json"
F28  = 2.8e10

NODES = [
    "D_Out", "DB_Out",
    "OUT_PAD", "OUT_REP",
    "Vin_ILEQ", "Vrep_ILEQ",
    "PORT0:p",
    "VDD", "AVDDL",
    "net1", "net2",
    "M8:g", "M8<0>:g", "M8<1>:g",
    "M9:g", "M16:g",
    "ctrl_bus",
]


def E(ws, expr):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return f"ERR:{ex}"


def ok(v):
    return v is not None and not (isinstance(v, str) and v.startswith("ERR")) and v != "nil"


def sc(v):
    try:
        return complex(str(v).replace(" ", ""))
    except Exception:
        return None


def main():
    ws   = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()
    dump = {}

    # ── Read current design variables ─────────────────────────────────
    raw_vars = E(ws, "asiGetDesignVarList(asiGetCurrentSession())")
    dvars = {}
    if isinstance(raw_vars, list):
        for p in raw_vars:
            if isinstance(p, (list, tuple)) and len(p) >= 2:
                dvars[str(p[0])] = str(p[1])
    dump["design_variables"] = dvars
    print("\n====== DESIGN VARIABLES ======")
    for k, v in dvars.items():
        print(f"  {k:20s} = {v}")

    # ── Re-run simulation ──────────────────────────────────────────────
    print("\n>>> Re-running simulation...")
    E(ws, "asiGenerateNetlist(asiGetCurrentSession())")
    try:
        ws["asiNetlist"](sess)
    except Exception:
        pass
    ws["asiRunSimulation"](sess)
    print(">>> Simulation done.")

    # ── DC ─────────────────────────────────────────────────────────────
    print("\n====== DC (dcOp) ======")
    dc_vals = {}
    for node in NODES:
        for res in ["dcOp", "tranOp"]:
            r = E(ws, f'value(v("{node}" ?result "{res}") 0)')
            if ok(r):
                dc_vals[node] = str(r)
                print(f"  V({node:25s}) = {r}")
                break
    dump["dc"] = dc_vals

    # ── AC @ 28 GHz ────────────────────────────────────────────────────
    print("\n====== AC @ 28 GHz ======")
    ac_vals = {}
    for node in NODES:
        r = E(ws, f'value(v("{node}" ?result "ac") {F28:.6e})')
        if ok(r):
            c = sc(r)
            if c is not None:
                mag_db = 20*np.log10(abs(c)) if abs(c) > 1e-15 else float("-inf")
                phase  = float(np.degrees(np.angle(c)))
                ac_vals[node] = {"mag_dB": float(mag_db), "phase_deg": phase}
                print(f"  V({node:25s}) = {abs(c):.4e} V  {mag_db:+8.2f} dB  {phase:+7.1f}°")
    dump["ac_28GHz"] = ac_vals

    # ── AC frequency sweep (key nodes) ────────────────────────────────
    print("\n====== AC SWEEP (key nodes, dB) ======")
    key = ["D_Out", "DB_Out", "OUT_PAD", "OUT_REP", "Vin_ILEQ", "Vrep_ILEQ", "PORT0:p"]
    fpts = [1, 5, 10, 14, 20, 28, 40, 56, 60]
    ac_sweep = {}
    for node in key:
        row = {}
        parts = [f"{node:20s}"]
        for fg in fpts:
            r = E(ws, f'value(v("{node}" ?result "ac") {fg*1e9:.6e})')
            if ok(r):
                c = sc(r)
                if c is not None:
                    db = 20*np.log10(abs(c)) if abs(c) > 1e-15 else float("-inf")
                    row[f"{fg}GHz"] = float(db)
                    parts.append(f"{fg}G:{db:+6.2f}")
        ac_sweep[node] = row
        print("  " + "  ".join(parts))
    dump["ac_sweep_dB"] = ac_sweep

    # ── TRAN @ t=0 ────────────────────────────────────────────────────
    print("\n====== TRAN @ t=0 ======")
    tran_vals = {}
    for node in NODES:
        r = E(ws, f'value(v("{node}" ?result "tran") 0)')
        if ok(r):
            tran_vals[node] = str(r)
            print(f"  V({node:25s})@t=0 = {r}")
    dump["tran_t0"] = tran_vals

    OUT.write_text(json.dumps(dump, indent=2, default=str), encoding="utf-8")
    print(f"\n>>> Saved → {OUT}")


if __name__ == "__main__":
    main()
