"""
Final raw dump — use correct result names: dcOp, ac, tran, sp
List ALL signals in each result type, then read values.
"""
from __future__ import annotations
from pathlib import Path
from skillbridge import Workspace
import json, numpy as np

ROOT = Path(r"d:/ECE1392/Final_Proj")
OUT  = ROOT / "raw_dump_final.json"
F28  = 2.8e10
dump = {}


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
    ws = Workspace.open(5055)

    # ── Design variables ──────────────────────────────────────────────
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

    # ── Signal list via getData / wave signals ─────────────────────────
    print("\n====== SIGNAL LIST (via getData) ======")
    sig_names = {}
    for res in ["ac", "tran", "dcOp", "tranOp", "sp"]:
        raw = E(ws, f'signalNames(getData("/D_Out" ?result "{res}"))')
        # Try alternative
        raw2 = E(ws, f'ocnGetSignals(?result "{res}")')
        raw3 = E(ws, f'getData(?result "{res}")')
        print(f"  [{res}] signalNames(getData D_Out): {str(raw)[:80]}")
        print(f"  [{res}] ocnGetSignals:               {str(raw2)[:80]}")
        # Try the correct SKILL api for listing all nets
        raw4 = E(ws, f'listFunctions("{res}")')
        print(f"  [{res}] listFunctions:               {str(raw4)[:80]}")
        sig_names[res] = str(raw)[:200]

    dump["signal_probe_apis"] = sig_names

    # List signals via correct PSF API
    print("\n  Trying PSF openSF / getSignals...")
    r1 = E(ws, 'psfGetSweepNames(psfOpen("/D_Out"))')
    r2 = E(ws, 'psfListSignals(psfOpen(psfGetResultDir(results())))')
    print(f"  psfGetSweepNames: {str(r1)[:100]}")
    print(f"  psfListSignals:   {str(r2)[:100]}")

    # ── DC operating point (dcOp) ─────────────────────────────────────
    print("\n====== DC OPERATING POINT (dcOp) ======")
    dc_nodes = [
        "D_Out", "DB_Out", "OUT_PAD", "OUT_REP",
        "Vin_ILEQ", "Vrep_ILEQ", "PORT0:p",
        "VDD", "AVDDL", "VSS",
        "net1", "net2",
        "M8:g", "M8<0>:g", "M8<1>:g",
        "M9:g", "M16:g",
        "ctrl_bus",
    ]
    dcop_vals = {}
    for node in dc_nodes:
        for res in ["dcOp", "tranOp", "dc"]:
            r = E(ws, f'value(v("{node}" ?result "{res}") 0)')
            if ok(r):
                dcop_vals[node] = {"result": res, "value": str(r)}
                print(f"  {res:8s}  V({node:25s}) = {r}")
                break
    dump["dc_op"] = dcop_vals

    # ── AC @ 28 GHz ───────────────────────────────────────────────────
    print("\n====== AC @ 28 GHz ======")
    ac_nodes = dc_nodes  # same set
    ac_vals = {}
    for node in ac_nodes:
        r = E(ws, f'value(v("{node}" ?result "ac") {F28:.6e})')
        if ok(r):
            c = sc(r)
            if c is not None:
                mag_db = 20*np.log10(abs(c)) if abs(c) > 1e-15 else float("-inf")
                phase  = float(np.degrees(np.angle(c)))
                ac_vals[node] = {"raw": str(r), "mag_V": abs(c), "mag_dB": float(mag_db), "phase_deg": phase}
                print(f"  V({node:25s}) = {abs(c):.4e} V  {mag_db:+8.2f} dB  {phase:+7.1f}°")
            else:
                ac_vals[node] = {"raw": str(r)}
    dump["ac_28GHz"] = ac_vals

    # ── AC @ multiple frequencies for key nodes ───────────────────────
    print("\n====== AC FREQUENCY SWEEP — key nodes ======")
    key_nodes = ["D_Out", "DB_Out", "OUT_PAD", "OUT_REP", "Vin_ILEQ", "Vrep_ILEQ", "PORT0:p"]
    freqs_ghz = [1, 5, 10, 14, 20, 28, 40, 56, 60]
    ac_sweep = {}
    for node in key_nodes:
        row = {}
        line_parts = [f"{node:20s}"]
        for fg in freqs_ghz:
            f = fg * 1e9
            r = E(ws, f'value(v("{node}" ?result "ac") {f:.6e})')
            if ok(r):
                c = sc(r)
                if c is not None:
                    mag_db = 20*np.log10(abs(c)) if abs(c) > 1e-15 else float("-inf")
                    row[f"{fg}GHz"] = float(mag_db)
                    line_parts.append(f"{fg}G:{mag_db:+6.2f}")
        ac_sweep[node] = row
        print("  " + "  ".join(line_parts))
    dump["ac_sweep_dB"] = ac_sweep

    # ── TRAN at t=0 ───────────────────────────────────────────────────
    print("\n====== TRAN @ t=0 ======")
    tran_vals = {}
    for node in dc_nodes:
        r = E(ws, f'value(v("{node}" ?result "tran") 0)')
        if ok(r):
            tran_vals[node] = str(r)
            print(f"  TRAN V({node:25s})@t=0 = {r}")
    dump["tran_t0"] = tran_vals

    # ── SP (S-params) ─────────────────────────────────────────────────
    print("\n====== SP results @ 28 GHz ======")
    sp_signals = ["S11", "S21", "S12", "S22", "PORT0:p", "D_Out"]
    sp_vals = {}
    for s in sp_signals:
        r = E(ws, f'value(v("{s}" ?result "sp") {F28:.6e})')
        if ok(r):
            sp_vals[s] = str(r)
            print(f"  SP  {s:20s} @ 28GHz = {r}")
    dump["sp_28GHz"] = sp_vals

    # ── Summary ───────────────────────────────────────────────────────
    print("\n====== AVAILABLE RESULT TYPES ======")
    r = E(ws, "results()")
    print(f"  {r}")
    dump["result_types"] = str(r)

    OUT.write_text(json.dumps(dump, indent=2, default=str), encoding="utf-8")
    print(f"\n>>> Full dump → {OUT}")


if __name__ == "__main__":
    main()
