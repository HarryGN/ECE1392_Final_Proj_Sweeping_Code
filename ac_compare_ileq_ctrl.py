from __future__ import annotations

import json
import math
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
OUT_JSON = ROOT / "ac_compare_ileq_ctrl_result.json"
OUT_PLOT = ROOT / "ac_compare_ileq_ctrl_1g_50g.png"

F_START = 1e9
F_STOP = 5e10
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


def configure_sp(ws):
    exprs = [
        "asiChangeAnalysis(asiGetCurrentSession() ?name 'sp ?enable t ?start \"1G\" ?stop \"50G\" ?sweepType 'log ?dec 100)",
        "asiChangeAnalysis(asiGetCurrentSession() ?name 'sp ?enable t ?start \"1G\" ?stop \"50G\")",
        "asiChangeAnalysis(asiGetCurrentSession() ?name 'sp ?enable t)",
    ]
    used = None
    for e in exprs:
        r = safe_eval(ws, e)
        if r is not None:
            used = e
            break
    return used


def pick_probe(ws):
    candidates = ["D_out", "/D_out", "d_out", "/d_out", "OUT_PAD", "/OUT_PAD", "s11", "/s11"]
    for c in candidates:
        v = safe_float(ws, f'db20(mag(value(v("{c}" ?result "sp") 2.8e10)))')
        if v is not None:
            return c
    return None


def sample_curve(ws, probe):
    freqs = np.logspace(math.log10(F_START), math.log10(F_STOP), NPTS)
    vals = []
    for f in freqs:
        v = safe_float(ws, f'db20(mag(value(v("{probe}" ?result "sp") {f:.6e})))')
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

    # Discover control var names.
    dvars_raw = safe_eval(ws, "asiGetDesignVarList(asiGetCurrentSession())")
    dnames = set()
    if isinstance(dvars_raw, list):
        for p in dvars_raw:
            if isinstance(p, (list, tuple)) and len(p) >= 1:
                dnames.add(str(p[0]))

    c0 = "V_CTRL0" if "V_CTRL0" in dnames else "ctrl0"
    c1 = "V_CTRL1" if "V_CTRL1" in dnames else "ctrl1"

    sp_expr = configure_sp(ws)
    run_sim(ws, sess)

    probe = pick_probe(ws)
    if probe is None:
        payload = {
            "status": "STOP",
            "message": "No readable AC probe found (D_out/OUT_PAD/s11).",
            "control_vars": [c0, c1],
            "sp_config_expr": sp_expr,
        }
        OUT_JSON.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print(json.dumps(payload, indent=2))
        return

    curves = []
    plt.figure(figsize=(8.6, 5.2))
    for label, v0, v1 in [("00", "0", "0"), ("11", "0.8", "0.8")]:
        set_var(ws, c0, v0)
        set_var(ws, c1, v1)
        run_sim(ws, sess)
        f, y = sample_curve(ws, probe)
        gain_28 = interp(f, y, 28e9)
        gain_1 = interp(f, y, 1e9)
        curves.append(
            {
                "ctrl": label,
                c0: v0,
                c1: v1,
                "gain_1g_db": gain_1,
                "gain_28g_db": gain_28,
            }
        )
        plt.semilogx(f / 1e9, y, lw=2.0, label=f"ctrl {label}")

    g00 = next((r for r in curves if r["ctrl"] == "00"), None)
    g11 = next((r for r in curves if r["ctrl"] == "11"), None)
    delta_28 = None
    if g00 and g11 and g00["gain_28g_db"] is not None and g11["gain_28g_db"] is not None:
        delta_28 = g11["gain_28g_db"] - g00["gain_28g_db"]

    plt.axvline(28.0, ls="--", lw=1.0, label="28 GHz")
    plt.title(f"ILEQ AC Comparison at {probe} (1-50GHz)")
    plt.xlabel("Frequency (GHz)")
    plt.ylabel("Gain (dB)")
    plt.grid(True, which="both", alpha=0.3)
    plt.legend()
    plt.tight_layout()
    plt.savefig(OUT_PLOT, dpi=180)
    plt.close()

    payload = {
        "status": "OK",
        "control_vars": [c0, c1],
        "sp_config_expr": sp_expr,
        "probe_used": probe,
        "curves": curves,
        "delta_28g_db_ctrl11_minus_ctrl00": delta_28,
        "phase2_success_vs_4p2db": (delta_28 is not None and delta_28 >= 4.2),
        "plot": str(OUT_PLOT),
    }
    OUT_JSON.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps(payload, indent=2))


if __name__ == "__main__":
    main()
