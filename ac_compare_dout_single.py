from __future__ import annotations

import json
import math
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
OUT_JSON = ROOT / "ac_compare_dout_single_result.json"
OUT_PLOT = ROOT / "ac_compare_dout_single_1g_50g.png"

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


def discover_ctrl(ws):
    raw = safe_eval(ws, "asiGetDesignVarList(asiGetCurrentSession())")
    names = set()
    if isinstance(raw, list):
        for p in raw:
            if isinstance(p, (list, tuple)) and len(p) > 0:
                names.add(str(p[0]))
    c0 = "V_CTRL0" if "V_CTRL0" in names else "ctrl0"
    c1 = "V_CTRL1" if "V_CTRL1" in names else "ctrl1"
    return c0, c1


def sample_curve(ws, node_name="D_Out"):
    freqs = np.logspace(math.log10(F_START), math.log10(F_STOP), NPTS)
    vals = []
    for f in freqs:
        v = safe_float(ws, f'db20(mag(value(v("{node_name}" ?result "ac") {f:.6e})))')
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

    try:
        ws["evalstring"]("asiChangeAnalysis(asiGetCurrentSession() ?name 'ac ?enable t)")
    except Exception:
        pass

    c0, c1 = discover_ctrl(ws)

    curves = []
    plt.figure(figsize=(8.6, 5.2))
    for label, v0, v1 in [("00", "0", "0"), ("11", "0.8", "0.8")]:
        set_var(ws, c0, v0)
        set_var(ws, c1, v1)
        run_sim(ws, sess)
        f, y = sample_curve(ws, "D_Out")
        g1 = interp(f, y, 1e9)
        g28 = interp(f, y, 28e9)
        curves.append({"ctrl": label, "gain_1g_db": g1, "gain_28g_db": g28, "peaking_28g_over_1g_db": None if (g1 is None or g28 is None) else (g28 - g1)})
        plt.semilogx(f / 1e9, y, lw=2.0, label=f"ctrl {label}")

    r00 = next((x for x in curves if x["ctrl"] == "00"), None)
    r11 = next((x for x in curves if x["ctrl"] == "11"), None)
    delta28 = None
    if r00 and r11 and r00["gain_28g_db"] is not None and r11["gain_28g_db"] is not None:
        delta28 = r11["gain_28g_db"] - r00["gain_28g_db"]

    plt.axvline(28.0, ls="--", lw=1.0, label="28 GHz")
    plt.title("AC Gain at D_Out (1-50GHz): ctrl 00 vs 11")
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
        "curves": curves,
        "delta_28g_db_ctrl11_minus_ctrl00": delta28,
        "target_4p2db_hit": bool(delta28 is not None and delta28 >= 4.2),
        "plot": str(OUT_PLOT),
    }

    OUT_JSON.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps(payload, indent=2))


if __name__ == "__main__":
    main()
