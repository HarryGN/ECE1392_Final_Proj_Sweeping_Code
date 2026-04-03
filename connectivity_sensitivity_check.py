from __future__ import annotations

import json
import math
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
OUT_JSON = ROOT / "connectivity_sensitivity_check_result.json"
OUT_CTRL_PLOT = ROOT / "ctrl_peaking_trend_1g_60g.png"
OUT_CAP_PLOT = ROOT / "vin_cap_trend_1g_60g.png"

F_START = 1e9
F_STOP = 6e10
NPTS = 401
VCTRL_HI = "0.8"
VCTRL_LO = "0"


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


def get_region_map(ws):
    out = {}
    for dev in ["/M1", "/M2", "/M3", "/M4"]:
        out[dev] = safe_eval(ws, f'OP("{dev}" "region")')
    return out


def all_region2(region_map):
    vals = [str(v) for v in region_map.values() if v is not None]
    if len(vals) < 4:
        return False
    return all(v in {"2", "sat", "SAT", "saturation"} for v in vals)


def pick_trace_expr(ws):
    # Pick one measurable SP trace for trend checks.
    candidates = ["/s21", "/OUT_PAD", "/out", "/net1", "/s11"]
    for c in candidates:
        expr = f'db20(mag(value(v("{c}" ?result "sp") 2.8e10)))'
        v = safe_float(ws, expr)
        if v is not None:
            return c
    return None


def sweep_curve(ws, sess, trace_name: str):
    run_sim(ws, sess)
    freqs = np.logspace(math.log10(F_START), math.log10(F_STOP), NPTS)
    vals = []
    for f in freqs:
        v = safe_float(ws, f'db20(mag(value(v("{trace_name}" ?result "sp") {f:.6e})))')
        vals.append(np.nan if v is None else v)
    return freqs, np.array(vals, dtype=float)


def main():
    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()

    # SP setup for requested trend view.
    safe_eval(
        ws,
        "asiChangeAnalysis(asiGetCurrentSession() ?name 'sp ?enable t ?start \"1G\" ?stop \"60G\" ?sweepType 'log ?dec 80)",
    )

    # 1) Fixed DC Check with AVDDL=0.5 and ctrl=11.
    set_var(ws, "AVDDL", "0.5")
    set_var(ws, "ctrl0", VCTRL_HI)
    set_var(ws, "ctrl1", VCTRL_HI)
    run_sim(ws, sess)

    region_map = get_region_map(ws)
    pass_region = all_region2(region_map)

    payload = {
        "step1_dc_check": {
            "forced": {"AVDDL": 0.5, "ctrl0": VCTRL_HI, "ctrl1": VCTRL_HI},
            "regions": {k: (None if v is None else str(v)) for k, v in region_map.items()},
            "all_region2": pass_region,
        }
    }

    if not pass_region:
        payload["status"] = "STOP"
        payload["message"] = "M1-M4 are not all in region 2."
        OUT_JSON.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print(json.dumps(payload, indent=2))
        return

    # 2) Peaking Trend vs ctrl<1:0> for 00,01,11.
    trace_name = pick_trace_expr(ws)
    if trace_name is None:
        payload["status"] = "STOP"
        payload["message"] = "No measurable SP trace found for trend plotting."
        OUT_JSON.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print(json.dumps(payload, indent=2))
        return

    ctrl_points = [
        ("00", VCTRL_LO, VCTRL_LO),
        ("01", VCTRL_LO, VCTRL_HI),
        ("11", VCTRL_HI, VCTRL_HI),
    ]

    ctrl_curves = []
    plt.figure(figsize=(8.4, 5.0))
    for label, c0, c1 in ctrl_points:
        set_var(ws, "ctrl0", c0)
        set_var(ws, "ctrl1", c1)
        freqs, vals = sweep_curve(ws, sess, trace_name)
        ctrl_curves.append({
            "ctrl": label,
            "ctrl0": c0,
            "ctrl1": c1,
            "value_28g_db": float(np.interp(28e9, freqs, vals)),
        })
        plt.semilogx(freqs / 1e9, vals, lw=1.7, label=f"ctrl {label}")

    plt.axvline(28, ls="--", lw=1.0)
    plt.title(f"AC Trend 1-60GHz vs ctrl using {trace_name}")
    plt.xlabel("Frequency (GHz)")
    plt.ylabel("dB")
    plt.grid(True, which="both", alpha=0.3)
    plt.legend()
    plt.tight_layout()
    plt.savefig(OUT_CTRL_PLOT, dpi=180)
    plt.close()

    # 3) Vin_cap impact at 10f, 50f, 100f with ctrl=11.
    set_var(ws, "ctrl0", VCTRL_HI)
    set_var(ws, "ctrl1", VCTRL_HI)

    cap_points = ["10f", "50f", "100f"]
    cap_curves = []
    plt.figure(figsize=(8.4, 5.0))
    for cap in cap_points:
        set_var(ws, "Vin_cap", cap)
        set_var(ws, "Vrep_cap", cap)
        freqs, vals = sweep_curve(ws, sess, trace_name)
        idx = int(np.nanargmax(vals))
        peak_f = float(freqs[idx])
        cap_curves.append(
            {
                "Vin_cap": cap,
                "peak_freq_hz": peak_f,
                "peak_freq_ghz": peak_f / 1e9,
                "peak_value_db": float(vals[idx]),
                "value_28g_db": float(np.interp(28e9, freqs, vals)),
            }
        )
        plt.semilogx(freqs / 1e9, vals, lw=1.7, label=f"Vin_cap={cap}")

    plt.axvline(28, ls="--", lw=1.0)
    plt.title(f"AC Trend 1-60GHz vs Vin_cap using {trace_name}")
    plt.xlabel("Frequency (GHz)")
    plt.ylabel("dB")
    plt.grid(True, which="both", alpha=0.3)
    plt.legend()
    plt.tight_layout()
    plt.savefig(OUT_CAP_PLOT, dpi=180)
    plt.close()

    payload["status"] = "OK"
    payload["trace_used"] = trace_name
    payload["step2_ctrl_trend"] = {
        "points": ctrl_curves,
        "plot": str(OUT_CTRL_PLOT),
    }
    payload["step3_vin_cap_trend"] = {
        "points": cap_curves,
        "plot": str(OUT_CAP_PLOT),
    }

    OUT_JSON.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps(payload, indent=2))


if __name__ == "__main__":
    main()
