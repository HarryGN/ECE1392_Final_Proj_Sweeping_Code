from __future__ import annotations

import json
import math
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
OUT_JSON = ROOT / "bias_trend_connectivity_check_result_v2.json"
OUT_CTRL = ROOT / "ileq_ctrl_trend_1g_60g_v2.png"
OUT_CAP = ROOT / "ileq_vincap_trend_1g_60g_v2.png"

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


def read_region(ws, dev_name: str):
    for e in [f'OP("{dev_name}" "region")', f'OP("/{dev_name}" "region")']:
        v = safe_eval(ws, e)
        if v is not None:
            return str(v), e
    return None, None


def region_report(ws):
    groups = {
        "Main Input Pair": ["M4", "M11"],
        "ILEQ Input Pair": ["M9<0>", "M9<1>", "M16<0>", "M16<1>"],
    }
    out = {}
    for g, devs in groups.items():
        out[g] = {}
        for d in devs:
            reg, expr = read_region(ws, d)
            out[g][d] = {"region": reg, "expr": expr}
    return out


def all_region2(rep):
    vals = []
    for grp in rep.values():
        for d in grp.values():
            vals.append(d["region"])
    if any(v is None for v in vals):
        return False
    return all(v in {"2", "sat", "SAT", "saturation"} for v in vals)


def available_sp_outputs(ws):
    out = safe_eval(ws, 'outputs(?map nil ?result "sp")')
    if not isinstance(out, list):
        return []
    return [str(x) for x in out]


def pick_trace(outputs: list[str]):
    # Prefer requested latch nodes if available, else fallback to s11.
    for n in ["D_out", "DB_out", "/D_out", "/DB_out", "OUT_PAD", "/OUT_PAD", "s21", "/s21", "s11", "/s11"]:
        if n in outputs or n.strip("/") in [o.strip("/") for o in outputs]:
            return n
    if "s11" in outputs:
        return "s11"
    return None


def sample_curve(ws, trace_name: str):
    freqs = np.logspace(math.log10(F_START), math.log10(F_STOP), NPTS)
    vals = []
    for f in freqs:
        expr = f'db20(mag(value(v("{trace_name}" ?result "sp") {f:.6e})))'
        v = safe_float(ws, expr)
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

    # Enable SP safely (without unsupported slots in this CIW build).
    safe_eval(ws, "asiChangeAnalysis(asiGetCurrentSession() ?name 'sp ?enable t)")

    # Step1 fixed condition.
    set_var(ws, "AVDDL", "0.5")
    set_var(ws, "ctrl0", "0.8")
    set_var(ws, "ctrl1", "0.8")
    run_sim(ws, sess)

    rep0 = region_report(ws)
    pass0 = all_region2(rep0)

    recovery = []
    recovered = pass0
    if not pass0:
        for avddl in ["0.50", "0.55", "0.60", "0.65"]:
            for mmb in [24, 32, 48, 64, 96, 128]:
                set_var(ws, "AVDDL", avddl)
                set_var(ws, "M_MAIN_BTM", str(mmb))
                set_var(ws, "ctrl0", "0.8")
                set_var(ws, "ctrl1", "0.8")
                run_sim(ws, sess)
                rr = region_report(ws)
                ok = all_region2(rr)
                recovery.append({"AVDDL": avddl, "M_MAIN_BTM": mmb, "all_region2": ok, "regions": rr})
                if ok:
                    recovered = True
                    break
            if recovered:
                break

    # Step2/3 baseline conditions.
    set_var(ws, "Vin_res", "12k")
    set_var(ws, "Vrep_res", "12k")
    set_var(ws, "Vin_cap", "25f")
    set_var(ws, "Vrep_cap", "25f")
    set_var(ws, "AVDDL", "0.45")

    run_sim(ws, sess)
    sp_out = available_sp_outputs(ws)
    trace = pick_trace(sp_out)

    ctrl_rows = []
    cap_rows = []
    ctrl_plot = None
    cap_plot = None

    if trace is not None:
        # Step2 ctrl sweep.
        plt.figure(figsize=(8.3, 5.0))
        for label, c0, c1 in [("00", "0", "0"), ("01", "0", "0.8"), ("11", "0.8", "0.8")]:
            set_var(ws, "ctrl0", c0)
            set_var(ws, "ctrl1", c1)
            run_sim(ws, sess)
            f, y = sample_curve(ws, trace)
            ctrl_rows.append({"ctrl": label, "ctrl0": c0, "ctrl1": c1, "gain_28g_db": interp(f, y, 28e9)})
            plt.semilogx(f / 1e9, y, lw=1.7, label=f"ctrl {label}")
        plt.axvline(28.0, ls="--", lw=1.0)
        plt.title(f"Ctrl Trend using {trace}")
        plt.xlabel("Frequency (GHz)")
        plt.ylabel("AC Gain (dB)")
        plt.grid(True, which="both", alpha=0.3)
        plt.legend()
        plt.tight_layout()
        plt.savefig(OUT_CTRL, dpi=180)
        plt.close()
        ctrl_plot = str(OUT_CTRL)

        # Step3 Vin_cap sweep.
        set_var(ws, "ctrl0", "0.8")
        set_var(ws, "ctrl1", "0.8")
        plt.figure(figsize=(8.3, 5.0))
        for cap in ["10f", "50f", "100f"]:
            set_var(ws, "Vin_cap", cap)
            set_var(ws, "Vrep_cap", cap)
            run_sim(ws, sess)
            f, y = sample_curve(ws, trace)
            idx = int(np.nanargmax(y)) if np.any(np.isfinite(y)) else None
            cap_rows.append(
                {
                    "Vin_cap": cap,
                    "gain_28g_db": interp(f, y, 28e9),
                    "peak_freq_hz": None if idx is None else float(f[idx]),
                    "peak_freq_ghz": None if idx is None else float(f[idx] / 1e9),
                }
            )
            plt.semilogx(f / 1e9, y, lw=1.7, label=f"Vin_cap={cap}")
        plt.axvline(28.0, ls="--", lw=1.0)
        plt.title(f"Vin_cap Trend using {trace}")
        plt.xlabel("Frequency (GHz)")
        plt.ylabel("AC Gain (dB)")
        plt.grid(True, which="both", alpha=0.3)
        plt.legend()
        plt.tight_layout()
        plt.savefig(OUT_CAP, dpi=180)
        plt.close()
        cap_plot = str(OUT_CAP)

    ctrl_vals = [x["gain_28g_db"] for x in ctrl_rows if x["gain_28g_db"] is not None]
    ctrl_span = None if len(ctrl_vals) < 2 else (max(ctrl_vals) - min(ctrl_vals))

    peaks = [x["peak_freq_hz"] for x in cap_rows if x["peak_freq_hz"] is not None]
    peak_shift = None if len(peaks) < 2 else (max(peaks) - min(peaks))

    payload = {
        "step1_operating_point": {
            "initial_regions": rep0,
            "initial_all_region2": pass0,
            "recovery_attempted": not pass0,
            "recovery_sweep": recovery,
            "recovered_all_region2": recovered,
        },
        "step2_ctrl_trend": {
            "sp_outputs": sp_out,
            "trace_used": trace,
            "rows": ctrl_rows,
            "gain_28g_span_db": ctrl_span,
            "curve_overlap_alarm": (ctrl_span is not None and ctrl_span < 0.2),
            "plot": ctrl_plot,
            "note": "If only s11 is available, this is not D_out/DB_out latch gain and cannot prove ILEQ path control.",
        },
        "step3_vincap_sensitivity": {
            "trace_used": trace,
            "rows": cap_rows,
            "peak_freq_shift_hz": peak_shift,
            "curve_no_move_alarm": (peak_shift is not None and peak_shift < 1e9),
            "plot": cap_plot,
            "note": "If curves do not move, either RC path is disconnected or measurement node does not include equalizer output.",
        },
    }

    OUT_JSON.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps(payload, indent=2))


if __name__ == "__main__":
    main()
