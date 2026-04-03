"""
ILEQ Peaking Sweep — Post Connection Fix
Strategy:
  1. Read all current design variable values
  2. Sweep nfin_ileq = 0 (ILEQ off) vs default value (ILEQ on)
  3. Also re-sweep V_CTRL0/V_CTRL1 with corrected connection
  4. Find which variable produces +4.2 dB peaking at 28GHz
"""
from __future__ import annotations

import json
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from pathlib import Path
from skillbridge import Workspace

ROOT    = Path(r"d:/ECE1392/Final_Proj")
OUT_JSON = ROOT / "ileq_peaking_post_fix_result.json"
OUT_PNG  = ROOT / "ileq_peaking_post_fix.png"

F_28G  = 2.8e10
PORT_P = "PORT0:p"
FREQS  = np.arange(1, 61, 1, dtype=float) * 1e9


def safe_eval(ws, expr: str):
    try:
        return ws["evalstring"](expr)
    except Exception:
        return None


def is_ok(v):
    return v is not None and not isinstance(v, dict)


def sc(v):
    if v is None:
        return None
    try:
        return complex(str(v).replace(" ", ""))
    except Exception:
        return None


def set_var(ws, name: str, value: str):
    safe_eval(ws, f'asiSetDesignVarVal(asiGetCurrentSession() "{name}" "{value}")')


def run_ac(ws, sess):
    safe_eval(ws, "asiChangeAnalysis(asiGetCurrentSession() ?name 'ac ?enable t)")
    safe_eval(ws, "asiGenerateNetlist(asiGetCurrentSession())")
    try:
        ws["asiNetlist"](sess)
    except Exception:
        pass
    ws["asiRunSimulation"](sess)


def read_ac_f(ws, node: str, f: float):
    v = safe_eval(ws, f'value(v("{node}" ?result "ac") {f:.6e})')
    return sc(v) if is_ok(v) else None


def read_all_vars(ws):
    raw = safe_eval(ws, "asiGetDesignVarList(asiGetCurrentSession())")
    d = {}
    if isinstance(raw, list):
        for p in raw:
            if isinstance(p, (list, tuple)) and len(p) >= 2:
                d[str(p[0])] = str(p[1])
    return d


def measure_se_gain_28g(ws):
    """Quick single-frequency measurement at 28GHz."""
    port_c  = read_ac_f(ws, PORT_P, F_28G)
    dout_c  = read_ac_f(ws, "D_Out", F_28G)
    dbout_c = read_ac_f(ws, "DB_Out", F_28G)
    port_mag = abs(port_c) if port_c is not None else 0.02

    se_db  = 20*np.log10(abs(dout_c)/port_mag)  if dout_c  is not None and port_mag > 0 else float("nan")
    db_db  = 20*np.log10(abs(dbout_c)/port_mag) if dbout_c is not None and port_mag > 0 else float("nan")
    return se_db, db_db, port_mag


def sweep_full(ws, sess, label: str):
    """Full frequency sweep, return list of SE gain dB values."""
    port_ref = read_ac_f(ws, PORT_P, F_28G)
    port_mag = abs(port_ref) if port_ref is not None else 0.02

    gains_se = []
    for f in FREQS:
        c = read_ac_f(ws, "D_Out", f)
        g = 20*np.log10(abs(c)/port_mag) if c is not None and port_mag > 0 else float("nan")
        gains_se.append(float(g))

    return gains_se


def main():
    ws   = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()

    print("\n" + "="*70)
    print("ILEQ Peaking Sweep — Post Connection Fix")
    print("="*70)

    # Step 1: Read current variable values
    vars_now = read_all_vars(ws)
    print("\n[Current Design Variable Values]")
    for k, v in vars_now.items():
        print(f"  {k:20s} = {v}")

    nfin_ileq_default = vars_now.get("nfin_ileq", "4")
    v_ctrl0_default   = vars_now.get("V_CTRL0", "0.8")
    v_ctrl1_default   = vars_now.get("V_CTRL1", "0.8")
    vin_cap_default   = vars_now.get("Vin_cap", "10f")
    vrep_cap_default  = vars_now.get("Vrep_cap", "10f")

    results = {}

    # ================================================================== #
    # EXPERIMENT A: nfin_ileq = 0 vs default
    # ================================================================== #
    print("\n" + "-"*70)
    print(f"EXPERIMENT A: nfin_ileq sweep (0=ILEQ off vs {nfin_ileq_default}=ILEQ on)")
    print("-"*70)

    # Restore to default ctrl state first
    set_var(ws, "V_CTRL0", "0.8")
    set_var(ws, "V_CTRL1", "0.8")

    # nfin_ileq = 0 (ILEQ disabled)
    set_var(ws, "nfin_ileq", "0")
    run_ac(ws, sess)
    gains_A_off = sweep_full(ws, sess, f"nfin_ileq=0")
    se_A_off, _, _ = measure_se_gain_28g(ws)
    print(f"  nfin_ileq=0         @ 28GHz: SE={se_A_off:.3f} dB")

    # nfin_ileq = default (ILEQ enabled)
    set_var(ws, "nfin_ileq", nfin_ileq_default)
    run_ac(ws, sess)
    gains_A_on = sweep_full(ws, sess, f"nfin_ileq={nfin_ileq_default}")
    se_A_on, _, _ = measure_se_gain_28g(ws)
    delta_A = se_A_on - se_A_off
    print(f"  nfin_ileq={nfin_ileq_default:5s}       @ 28GHz: SE={se_A_on:.3f} dB  →  ΔGain={delta_A:+.3f} dB")

    results["experiment_A_nfin_ileq"] = {
        "var":      "nfin_ileq",
        "off_val":  "0",
        "on_val":   nfin_ileq_default,
        "se_off_28G": se_A_off,
        "se_on_28G":  se_A_on,
        "delta_28G":  delta_A,
    }

    # ================================================================== #
    # EXPERIMENT B: V_CTRL0/V_CTRL1 (post connection fix)
    # ================================================================== #
    print("\n" + "-"*70)
    print("EXPERIMENT B: V_CTRL0/V_CTRL1 sweep (post connection fix)")
    print("-"*70)

    set_var(ws, "nfin_ileq", nfin_ileq_default)  # restore

    # ctrl = 00 (both 0V)
    set_var(ws, "V_CTRL0", "0")
    set_var(ws, "V_CTRL1", "0")
    run_ac(ws, sess)
    gains_B_off = sweep_full(ws, sess, "ctrl=00")
    se_B_off, _, _ = measure_se_gain_28g(ws)
    print(f"  CTRL=00             @ 28GHz: SE={se_B_off:.3f} dB")

    # ctrl = 11 (both 0.8V)
    set_var(ws, "V_CTRL0", "0.8")
    set_var(ws, "V_CTRL1", "0.8")
    run_ac(ws, sess)
    gains_B_on = sweep_full(ws, sess, "ctrl=11")
    se_B_on, _, _ = measure_se_gain_28g(ws)
    delta_B = se_B_on - se_B_off
    print(f"  CTRL=11             @ 28GHz: SE={se_B_on:.3f} dB  →  ΔGain={delta_B:+.3f} dB")

    results["experiment_B_ctrl"] = {
        "var":       "V_CTRL0/V_CTRL1",
        "off_val":   "0/0",
        "on_val":    "0.8/0.8",
        "se_off_28G": se_B_off,
        "se_on_28G":  se_B_on,
        "delta_28G":  delta_B,
    }

    # ================================================================== #
    # EXPERIMENT C: nfin_ileq sweep WITH ctrl=11
    # ================================================================== #
    print("\n" + "-"*70)
    print("EXPERIMENT C: nfin_ileq sweep with CTRL=11 (combined)")
    print("-"*70)

    set_var(ws, "V_CTRL0", "0.8")
    set_var(ws, "V_CTRL1", "0.8")

    set_var(ws, "nfin_ileq", "0")
    run_ac(ws, sess)
    gains_C_off = sweep_full(ws, sess, "nfin=0,ctrl=11")
    se_C_off, _, _ = measure_se_gain_28g(ws)
    print(f"  nfin_ileq=0+ctrl=11 @ 28GHz: SE={se_C_off:.3f} dB")

    set_var(ws, "nfin_ileq", nfin_ileq_default)
    run_ac(ws, sess)
    gains_C_on = sweep_full(ws, sess, f"nfin={nfin_ileq_default},ctrl=11")
    se_C_on, _, _ = measure_se_gain_28g(ws)
    delta_C = se_C_on - se_C_off
    print(f"  nfin={nfin_ileq_default}+ctrl=11    @ 28GHz: SE={se_C_on:.3f} dB  →  ΔGain={delta_C:+.3f} dB")

    results["experiment_C_combined"] = {
        "se_off_28G": se_C_off,
        "se_on_28G":  se_C_on,
        "delta_28G":  delta_C,
    }

    # ================================================================== #
    # Best experiment summary
    # ================================================================== #
    best_exp = max(
        [("A: nfin_ileq", delta_A), ("B: CTRL", delta_B), ("C: combined", delta_C)],
        key=lambda x: x[1] if not np.isnan(x[1]) else -999
    )

    print("\n" + "="*70)
    print("PEAKING VERDICT: 28 GHz")
    print("="*70)
    print(f"  Exp A (nfin_ileq 0→{nfin_ileq_default}):   ΔGain = {delta_A:+.3f} dB")
    print(f"  Exp B (CTRL 00→11):      ΔGain = {delta_B:+.3f} dB")
    print(f"  Exp C (nfin+CTRL combo): ΔGain = {delta_C:+.3f} dB")
    print(f"\n  Best: {best_exp[0]}  →  {best_exp[1]:+.3f} dB")

    if best_exp[1] >= 3.5:
        verdict = f"★ PEAKING ACHIEVED! {best_exp[1]:+.1f} dB via {best_exp[0]} ★"
    elif best_exp[1] >= 0.5:
        verdict = f"◐ Partial peaking {best_exp[1]:+.1f} dB — ILEQ partially active"
    else:
        verdict = "✗ Still no peaking — connection may not be fully routing yet"

    print(f"\n  {verdict}")
    print("="*70)

    results["best_experiment"] = best_exp[0]
    results["best_delta_28G_dB"] = float(best_exp[1])
    results["verdict"] = verdict

    # ================================================================== #
    # Plot: best performing experiment
    # ================================================================== #
    # Use experiment A (nfin_ileq) for plot as it's the most direct ILEQ control
    fg = np.array([f/1e9 for f in FREQS])
    delta_A_arr = np.array(gains_A_on) - np.array(gains_A_off)
    delta_B_arr = np.array(gains_B_on) - np.array(gains_B_off)
    delta_C_arr = np.array(gains_C_on) - np.array(gains_C_off)

    fig, axes = plt.subplots(2, 1, figsize=(12, 9), sharex=True)
    fig.suptitle("ILEQ Peaking Analysis — Post Connection Fix", fontsize=13)

    ax1, ax2 = axes

    # Raw gains
    ax1.plot(fg, gains_A_off, "b--", lw=1.5, label=f"nfin_ileq=0 (ILEQ off)")
    ax1.plot(fg, gains_A_on,  "r-",  lw=2,   label=f"nfin_ileq={nfin_ileq_default} (ILEQ on)")
    ax1.plot(fg, gains_B_off, "c--", lw=1,   label="CTRL=00")
    ax1.plot(fg, gains_B_on,  "m-",  lw=1,   label="CTRL=11")
    ax1.axvline(28, color="gray", ls=":", lw=1)
    ax1.set_ylabel("SE Gain D_Out/PORT0 (dB)")
    ax1.legend(fontsize=8)
    ax1.grid(True, alpha=0.3)
    ax1.set_title("Single-Ended Gain (raw)")

    # Delta gain — all experiments
    ax2.plot(fg, delta_A_arr, "g-",  lw=2.5, label=f"ΔGain: nfin_ileq 0→{nfin_ileq_default}")
    ax2.plot(fg, delta_B_arr, "m--", lw=1.5, label="ΔGain: CTRL 00→11")
    ax2.plot(fg, delta_C_arr, "k:",  lw=1.5, label="ΔGain: combined")
    ax2.axhline(4.2, color="orange", ls="--", lw=1.5, label="+4.2 dB target")
    ax2.axhline(0,   color="black",  ls=":",  lw=1)
    ax2.axvline(28,  color="gray",   ls=":",  lw=1, label="28 GHz")
    ax2.set_xlabel("Frequency (GHz)")
    ax2.set_ylabel("ΔGain (dB)")
    ax2.legend(fontsize=8)
    ax2.grid(True, alpha=0.3)
    ax2.set_title("Peaking Delta Comparison")

    plt.tight_layout()
    plt.savefig(OUT_PNG, dpi=150, bbox_inches="tight")
    plt.close()

    OUT_JSON.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"\nPlot → {OUT_PNG}")
    print(f"JSON → {OUT_JSON}")


if __name__ == "__main__":
    main()
