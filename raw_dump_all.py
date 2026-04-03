"""
Raw dump: List all available signals, then read DC/AC/tran values for each.
No analysis — just print what the simulator actually has.
"""
from __future__ import annotations
from pathlib import Path
from skillbridge import Workspace
import json

ROOT = Path(r"d:/ECE1392/Final_Proj")
OUT  = ROOT / "raw_dump_all.json"


def safe_eval(ws, expr: str):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return f"ERR: {ex}"


def is_ok(v):
    return v is not None and not isinstance(v, dict) and not (isinstance(v, str) and v.startswith("ERR"))


def sc(v):
    if v is None:
        return None
    try:
        return complex(str(v).replace(" ", ""))
    except Exception:
        return None


def main():
    ws   = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()

    dump = {}

    # ── 1. Design variables ───────────────────────────────────────────
    raw_vars = safe_eval(ws, "asiGetDesignVarList(asiGetCurrentSession())")
    design_vars = {}
    if isinstance(raw_vars, list):
        for p in raw_vars:
            if isinstance(p, (list, tuple)) and len(p) >= 2:
                design_vars[str(p[0])] = str(p[1])
    dump["design_variables"] = design_vars

    print("\n====== DESIGN VARIABLES ======")
    for k, v in design_vars.items():
        print(f"  {k:20s} = {v}")

    # ── 2. All signal names in waveform DB ────────────────────────────
    sig_ac   = safe_eval(ws, 'listSignals(?result "ac")')
    sig_dc   = safe_eval(ws, 'listSignals(?result "dc")')
    sig_tran = safe_eval(ws, 'listSignals(?result "tran")')

    def clean_siglist(raw):
        if isinstance(raw, list):
            return [str(s) for s in raw]
        if isinstance(raw, str) and not raw.startswith("ERR"):
            return [raw]
        return []

    sigs_ac   = clean_siglist(sig_ac)
    sigs_dc   = clean_siglist(sig_dc)
    sigs_tran = clean_siglist(sig_tran)

    dump["signal_names_ac"]   = sigs_ac
    dump["signal_names_dc"]   = sigs_dc
    dump["signal_names_tran"] = sigs_tran

    print(f"\n====== SIGNAL NAMES — AC ({len(sigs_ac)} signals) ======")
    for s in sigs_ac:
        print(f"  {s}")

    print(f"\n====== SIGNAL NAMES — DC ({len(sigs_dc)} signals) ======")
    for s in sigs_dc:
        print(f"  {s}")

    print(f"\n====== SIGNAL NAMES — TRAN ({len(sigs_tran)} signals) ======")
    for s in sigs_tran:
        print(f"  {s}")

    # ── 3. DC values for every DC signal ─────────────────────────────
    print(f"\n====== DC VALUES ======")
    dc_vals = {}
    for s in sigs_dc:
        # voltage
        v = safe_eval(ws, f'value(v("{s}" ?result "dc") 0)')
        if is_ok(v):
            dc_vals[s] = str(v)
            print(f"  V({s:30s}) = {v}")
        else:
            # current
            i = safe_eval(ws, f'value(i("{s}" ?result "dc") 0)')
            if is_ok(i):
                dc_vals[s] = f"I={i}"
                print(f"  I({s:30s}) = {i}")
    dump["dc_values"] = dc_vals

    # ── 4. AC values at 28 GHz for every AC signal ───────────────────
    F28 = 2.8e10
    print(f"\n====== AC VALUES @ 28 GHz ======")
    ac_vals = {}
    import numpy as np
    for s in sigs_ac:
        v = safe_eval(ws, f'value(v("{s}" ?result "ac") {F28:.6e})')
        if is_ok(v):
            c = sc(v)
            if c is not None:
                mag_db = 20*np.log10(abs(c)) if abs(c) > 1e-15 else float("-inf")
                phase  = np.degrees(np.angle(c))
                ac_vals[s] = {"raw": str(v), "mag_dB": float(mag_db), "phase_deg": float(phase)}
                print(f"  V({s:30s}) = {abs(c):.4e} V  |  {mag_db:+8.2f} dB  |  {phase:+8.1f}°")
            else:
                ac_vals[s] = {"raw": str(v)}
                print(f"  V({s:30s}) = {v}")
    dump["ac_values_28GHz"] = ac_vals

    # ── 5. Tran: read at t=0 and t=max ───────────────────────────────
    print(f"\n====== TRAN VALUES (sample at t=0 and max) ======")
    tran_vals = {}
    if sigs_tran:
        # get tran time axis extent
        t_axis = safe_eval(ws, 'xvalues(v("D_Out" ?result "tran"))')
        t_max = None
        if isinstance(t_axis, list) and len(t_axis) > 1:
            t_max = float(t_axis[-1])
        elif isinstance(t_axis, str) and not t_axis.startswith("ERR"):
            try:
                t_max = float(t_axis.strip().split()[-1])
            except Exception:
                pass

        t_points = [0.0]
        if t_max is not None:
            t_points.append(t_max)

        for s in sigs_tran[:30]:   # cap at 30 to avoid overflow
            s_data = {}
            for t in t_points:
                v = safe_eval(ws, f'value(v("{s}" ?result "tran") {t:.6e})')
                if is_ok(v):
                    s_data[f"t={t:.3e}"] = str(v)
            if s_data:
                tran_vals[s] = s_data
                print(f"  {s:30s}: {s_data}")
    dump["tran_values_sample"] = tran_vals

    # ── Save ──────────────────────────────────────────────────────────
    OUT.write_text(json.dumps(dump, indent=2), encoding="utf-8")
    print(f"\n>>> Full dump → {OUT}")


if __name__ == "__main__":
    main()
