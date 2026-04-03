from __future__ import annotations

import json
import math
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
OUT_JSON = ROOT / "saturation_recovery_phase2_result.json"
OUT_PLOT = ROOT / "dout_ctrl_comparison_phase2.png"

M_MAIN_BTM_VALUES = [64, 72, 80, 96, 112, 128]
AVDDL_VALUES = [0.30, 0.35, 0.40, 0.45, 0.50, 0.55, 0.60]
F_START = 1e9
F_STOP = 6e10
NPTS = 401


def safe_eval(ws, expr: str):
    try:
        return ws["evalstring"](expr)
    except Exception:
        return None


def safe_float(ws, expr: str):
    v = safe_eval(ws, expr)
    if v is None:
        return None
    try:
        return float(v)
    except Exception:
        return None


def set_var(ws, name: str, value):
    safe_eval(ws, f'asiSetDesignVarVal(asiGetCurrentSession() "{name}" "{value}")')


def run_sim(ws, sess):
    safe_eval(ws, "asiGenerateNetlist(asiGetCurrentSession())")
    try:
        ws["asiNetlist"](sess)
    except Exception:
        pass
    ws["asiRunSimulation"](sess)


def region(ws, dev_path: str):
    return safe_eval(ws, f'OP("{dev_path}" "region")')


def try_gain_probe(ws):
    candidates = [
        "D_out",
        "/D_out",
        "d_out",
        "/d_out",
        "DB_out",
        "/DB_out",
    ]
    for name in candidates:
        expr = f'db20(mag(value(v("{name}" ?result "sp") 2.8e10)))'
        val = safe_float(ws, expr)
        if val is not None:
            return name
    return None


def sample_curve(ws, probe_name: str):
    freqs = np.logspace(math.log10(F_START), math.log10(F_STOP), NPTS)
    vals = []
    for f in freqs:
        v = safe_float(ws, f'db20(mag(value(v("{probe_name}" ?result "sp") {f:.6e})))')
        vals.append(np.nan if v is None else v)
    return freqs, np.array(vals, dtype=float)


def interp(freqs, vals, f0):
    ok = np.isfinite(vals)
    if np.sum(ok) < 2:
        return None
    return float(np.interp(f0, freqs[ok], vals[ok]))


def main():
    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()

    # Ensure SP enabled in a CIW-compatible way.
    try:
        ws["evalstring"]("asiChangeAnalysis(asiGetCurrentSession() ?name 'sp ?enable t)")
    except Exception:
        pass

    # Recovery sweep.
    sweep_rows = []
    saturated = None
    for mmb in M_MAIN_BTM_VALUES:
        for avddl in AVDDL_VALUES:
            set_var(ws, "M_MAIN_BTM", mmb)
            set_var(ws, "AVDDL", avddl)
            run_sim(ws, sess)
            reg_m4 = region(ws, "/M4")
            reg_m9 = region(ws, "/M9<0>")
            row = {
                "M_MAIN_BTM": mmb,
                "AVDDL": avddl,
                "M4_region": None if reg_m4 is None else str(reg_m4),
                "M9_0_region": None if reg_m9 is None else str(reg_m9),
                "pass": (str(reg_m4) == "2" and str(reg_m9) == "2"),
            }
            sweep_rows.append(row)
            if row["pass"]:
                saturated = row
                break
        if saturated is not None:
            break

    payload = {
        "priority1_sweep": sweep_rows,
        "saturated_bias_point": saturated,
    }

    if saturated is None:
        payload["status"] = "STOP"
        payload["message"] = "No saturated bias point found where /M4 and /M9<0> are both in region 2."
        OUT_JSON.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print(json.dumps(payload, indent=2))
        return

    # Priority 2: AC gain at D_out while toggling ctrl.
    set_var(ws, "M_MAIN_BTM", saturated["M_MAIN_BTM"])
    set_var(ws, "AVDDL", saturated["AVDDL"])
    run_sim(ws, sess)

    probe = try_gain_probe(ws)
    payload["ac_probe_used"] = probe

    if probe is None:
        payload["status"] = "STOP"
        payload["message"] = "Saturated bias found, but D_out is not readable in SP results."
        OUT_JSON.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print(json.dumps(payload, indent=2))
        return

    ctrl_rows = []
    plt.figure(figsize=(8.5, 5.1))
    for label, c0, c1 in [("00", "0", "0"), ("01", "0", "0.8"), ("11", "0.8", "0.8")]:
        set_var(ws, "ctrl0", c0)
        set_var(ws, "ctrl1", c1)
        run_sim(ws, sess)
        freqs, vals = sample_curve(ws, probe)
        val_1g = interp(freqs, vals, 1e9)
        val_28g = interp(freqs, vals, 28e9)
        peaking = None if (val_1g is None or val_28g is None) else (val_28g - val_1g)
        ctrl_rows.append(
            {
                "ctrl": label,
                "ctrl0": c0,
                "ctrl1": c1,
                "gain_1g_db": val_1g,
                "gain_28g_db": val_28g,
                "peaking_28g_over_1g_db": peaking,
            }
        )
        plt.semilogx(freqs / 1e9, vals, lw=1.8, label=f"ctrl {label}")

    plt.axvline(28.0, ls="--", lw=1.0)
    plt.title(f"AC Gain at {probe} Under Saturated Bias")
    plt.xlabel("Frequency (GHz)")
    plt.ylabel("Gain (dB)")
    plt.grid(True, which="both", alpha=0.3)
    plt.legend()
    plt.tight_layout()
    plt.savefig(OUT_PLOT, dpi=180)
    plt.close()

    best_peaking = None
    if ctrl_rows:
        valid = [r for r in ctrl_rows if r["peaking_28g_over_1g_db"] is not None]
        if valid:
            best_peaking = max(valid, key=lambda r: r["peaking_28g_over_1g_db"])

    payload["status"] = "OK"
    payload["priority2_ctrl_sweep"] = ctrl_rows
    payload["comparison_plot"] = str(OUT_PLOT)
    payload["phase2_success"] = bool(best_peaking is not None and best_peaking["peaking_28g_over_1g_db"] >= 4.2)
    payload["best_ctrl_by_peaking"] = best_peaking

    OUT_JSON.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps(payload, indent=2))


if __name__ == "__main__":
    main()
