from __future__ import annotations

import json
import math
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
OUT_JSON = ROOT / "bias_trend_connectivity_check_result.json"
OUT_CTRL = ROOT / "ileq_ctrl_trend_1g_60g.png"
OUT_CAP = ROOT / "ileq_vincap_trend_1g_60g.png"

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
    # Try literal name first then with leading '/'.
    exprs = [f'OP("{dev_name}" "region")', f'OP("/{dev_name}" "region")']
    for e in exprs:
        v = safe_eval(ws, e)
        if v is not None:
            return str(v), e
    return None, None


def read_target_regions(ws):
    targets = {
        "Main Input Pair": ["M4", "M11"],
        "ILEQ Input Pair": ["M9<0>", "M9<1>", "M16<0>", "M16<1>"],
    }
    result = {}
    for grp, devs in targets.items():
        result[grp] = {}
        for d in devs:
            reg, expr = read_region(ws, d)
            result[grp][d] = {"region": reg, "expr": expr}
    return result


def all_region2(region_map):
    vals = []
    for grp in region_map.values():
        for dev in grp.values():
            vals.append(dev["region"])
    # Need all measurable and in saturation.
    if any(v is None for v in vals):
        return False
    return all(v in {"2", "sat", "SAT", "saturation"} for v in vals)


def choose_gain_expr(ws):
    # Prefer latch input differential nodes per user request.
    preferred = [
        '(db20(mag(v("/D_out" ?result "sp")-v("/DB_out" ?result "sp"))))',
        '(db20(mag(v("/d_out" ?result "sp")-v("/db_out" ?result "sp"))))',
        '(db20(mag(v("/OUT_PAD" ?result "sp")-v("/OUT_REP" ?result "sp"))))',
        '(db20(mag(v("/net1" ?result "sp")-v("/net2" ?result "sp"))))',
        '(db20(mag(v("/s21" ?result "sp"))))',
        '(db20(mag(v("/s11" ?result "sp"))))',
    ]
    for p in preferred:
        test = safe_float(ws, f'value({p} 2.8e10)')
        if test is not None:
            return p
    return None


def sample_curve(ws, expr_wave: str):
    freqs = np.logspace(math.log10(F_START), math.log10(F_STOP), NPTS)
    vals = []
    for f in freqs:
        v = safe_float(ws, f'value({expr_wave} {f:.6e})')
        vals.append(np.nan if v is None else v)
    return freqs, np.array(vals, dtype=float)


def interp_safe(freqs, vals, target_hz: float):
    if np.all(np.isnan(vals)):
        return None
    ok = np.isfinite(vals)
    if np.sum(ok) < 2:
        return None
    return float(np.interp(target_hz, freqs[ok], vals[ok]))


def main():
    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()

    # Ensure requested baseline conditions.
    set_var(ws, "AVDDL", "0.45")
    set_var(ws, "Vin_res", "12k")
    set_var(ws, "Vrep_res", "12k")
    set_var(ws, "Vin_cap", "25f")
    set_var(ws, "Vrep_cap", "25f")

    # 1) Operating point check at AVDDL=0.5 and ctrl=11.
    set_var(ws, "AVDDL", "0.5")
    set_var(ws, "ctrl0", "0.8")
    set_var(ws, "ctrl1", "0.8")
    run_sim(ws, sess)

    region_initial = read_target_regions(ws)
    pass_initial = all_region2(region_initial)

    # Try to push into region2 by AVDDL/M_MAIN_BTM if needed.
    recovery = []
    recovered = pass_initial
    if not pass_initial:
        for avddl in ["0.50", "0.55", "0.60", "0.65"]:
            for mmb in [24, 32, 48, 64, 96, 128]:
                set_var(ws, "AVDDL", avddl)
                set_var(ws, "M_MAIN_BTM", str(mmb))
                set_var(ws, "ctrl0", "0.8")
                set_var(ws, "ctrl1", "0.8")
                run_sim(ws, sess)
                regs = read_target_regions(ws)
                ok = all_region2(regs)
                recovery.append({"AVDDL": avddl, "M_MAIN_BTM": mmb, "all_region2": ok, "regions": regs})
                if ok:
                    recovered = True
                    break
            if recovered:
                break

    # 2) ctrl trend check (00, 01, 11) with fixed params.
    set_var(ws, "Vin_res", "12k")
    set_var(ws, "Vrep_res", "12k")
    set_var(ws, "Vin_cap", "25f")
    set_var(ws, "Vrep_cap", "25f")
    set_var(ws, "AVDDL", "0.45")

    safe_eval(
        ws,
        "asiChangeAnalysis(asiGetCurrentSession() ?name 'sp ?enable t ?start \"1G\" ?stop \"60G\" ?sweepType 'log ?dec 80)",
    )

    run_sim(ws, sess)
    gain_expr = choose_gain_expr(ws)

    ctrl_rows = []
    ctrl_plot_ok = False
    if gain_expr is not None:
        plt.figure(figsize=(8.3, 5.0))
        for label, c0, c1 in [("00", "0", "0"), ("01", "0", "0.8"), ("11", "0.8", "0.8")]:
            set_var(ws, "ctrl0", c0)
            set_var(ws, "ctrl1", c1)
            run_sim(ws, sess)
            freqs, vals = sample_curve(ws, gain_expr)
            v28 = interp_safe(freqs, vals, 28e9)
            ctrl_rows.append({"ctrl": label, "ctrl0": c0, "ctrl1": c1, "gain_28g_db": v28})
            plt.semilogx(freqs / 1e9, vals, lw=1.7, label=f"ctrl {label}")
        plt.axvline(28.0, ls="--", lw=1.0)
        plt.title("ILEQ Ctrl Trend (1-60GHz)")
        plt.xlabel("Frequency (GHz)")
        plt.ylabel("AC Gain (dB)")
        plt.grid(True, which="both", alpha=0.3)
        plt.legend()
        plt.tight_layout()
        plt.savefig(OUT_CTRL, dpi=180)
        plt.close()
        ctrl_plot_ok = True

    # 3) Vin_cap sensitivity at 10f/50f/100f with ctrl=11.
    cap_rows = []
    cap_plot_ok = False
    if gain_expr is not None:
        set_var(ws, "ctrl0", "0.8")
        set_var(ws, "ctrl1", "0.8")
        plt.figure(figsize=(8.3, 5.0))
        for cap in ["10f", "50f", "100f"]:
            set_var(ws, "Vin_cap", cap)
            set_var(ws, "Vrep_cap", cap)
            run_sim(ws, sess)
            freqs, vals = sample_curve(ws, gain_expr)
            if np.all(np.isnan(vals)):
                peak_f = None
                peak_v = None
            else:
                idx = int(np.nanargmax(vals))
                peak_f = float(freqs[idx])
                peak_v = float(vals[idx])
            cap_rows.append(
                {
                    "Vin_cap": cap,
                    "peak_freq_hz": peak_f,
                    "peak_freq_ghz": None if peak_f is None else peak_f / 1e9,
                    "peak_gain_db": peak_v,
                    "gain_28g_db": interp_safe(freqs, vals, 28e9),
                }
            )
            plt.semilogx(freqs / 1e9, vals, lw=1.7, label=f"Vin_cap={cap}")
        plt.axvline(28.0, ls="--", lw=1.0)
        plt.title("Vin_cap Sensitivity (1-60GHz)")
        plt.xlabel("Frequency (GHz)")
        plt.ylabel("AC Gain (dB)")
        plt.grid(True, which="both", alpha=0.3)
        plt.legend()
        plt.tight_layout()
        plt.savefig(OUT_CAP, dpi=180)
        plt.close()
        cap_plot_ok = True

    # Trend diagnostics.
    ctrl_values = [r["gain_28g_db"] for r in ctrl_rows if r["gain_28g_db"] is not None]
    ctrl_span = None if len(ctrl_values) < 2 else (max(ctrl_values) - min(ctrl_values))
    ctrl_overlap_alarm = (ctrl_span is not None and ctrl_span < 0.2)

    peak_freqs = [r["peak_freq_hz"] for r in cap_rows if r["peak_freq_hz"] is not None]
    cap_shift = None if len(peak_freqs) < 2 else (max(peak_freqs) - min(peak_freqs))
    cap_no_move_alarm = (cap_shift is not None and cap_shift < 1e9)

    payload = {
        "step1_operating_point": {
            "initial_regions": region_initial,
            "initial_all_region2": pass_initial,
            "recovery_attempted": not pass_initial,
            "recovery_sweep": recovery,
            "recovered_all_region2": recovered,
        },
        "step2_ctrl_trend": {
            "gain_expr_used": gain_expr,
            "rows": ctrl_rows,
            "gain_28g_span_db": ctrl_span,
            "curve_overlap_alarm": ctrl_overlap_alarm,
            "plot": str(OUT_CTRL) if ctrl_plot_ok else None,
            "note": "If overlap alarm true, check M9/M16 gate connectivity.",
        },
        "step3_vincap_sensitivity": {
            "gain_expr_used": gain_expr,
            "rows": cap_rows,
            "peak_freq_shift_hz": cap_shift,
            "curve_no_move_alarm": cap_no_move_alarm,
            "plot": str(OUT_CAP) if cap_plot_ok else None,
            "note": "If no-move alarm true, measurement node may not include equalizer output.",
        },
    }

    OUT_JSON.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps(payload, indent=2))


if __name__ == "__main__":
    main()
