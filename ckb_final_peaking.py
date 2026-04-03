"""
CKB Targeted Sweep — Post Connection Fix (CKB now valid design variable)
CKB=0V (isolated) vs CKB=0.8V (cross-coupled M8 gates) with nfin_ileq=6
"""
from __future__ import annotations

import json
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from pathlib import Path
from skillbridge import Workspace

ROOT     = Path(r"d:/ECE1392/Final_Proj")
OUT_JSON = ROOT / "ckb_final_peaking_result.json"
OUT_PNG  = ROOT / "ckb_final_peaking.png"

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


def sweep_full(ws, label: str):
    """Full 1-60 GHz sweep. Return (freqs_ghz, SE_gain_db, SE_gain_db2, diff_gain_db)."""
    port_ref  = read_ac_f(ws, PORT_P, F_28G)
    port_mag  = abs(port_ref) if port_ref is not None else 0.02

    se1_arr, se2_arr, diff_arr = [], [], []

    for f in FREQS:
        d_c  = read_ac_f(ws, "D_Out",  f)
        db_c = read_ac_f(ws, "DB_Out", f)

        se1 = 20*np.log10(abs(d_c)/port_mag)  if d_c  is not None and port_mag>0 else float("nan")
        se2 = 20*np.log10(abs(db_c)/port_mag) if db_c is not None and port_mag>0 else float("nan")

        if d_c is not None and db_c is not None:
            diff_v = abs(d_c - db_c)
            dg = 20*np.log10(diff_v/port_mag) if diff_v > 1e-15 else float("-inf")
        else:
            dg = float("nan")

        se1_arr.append(float(se1))
        se2_arr.append(float(se2))
        diff_arr.append(float(dg))

        marker = "  ← 28G" if abs(f - F_28G) < 0.5e9 else ""
        print(f"  {f/1e9:5.0f} GHz  D_Out={se1:+6.3f} dB  DB_Out={se2:+6.3f} dB  Diff={dg:+7.3f} dB{marker}")

    return se1_arr, se2_arr, diff_arr


def main():
    ws   = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()

    print("\n" + "="*70)
    print("CKB Targeted Sweep — Isolate ILEQ M8 Cross-coupling Effect")
    print("="*70)

    # Fix nfin_ileq=6, V_CTRL0=0.8, V_CTRL1=0.8
    set_var(ws, "nfin_ileq", "6")
    set_var(ws, "V_CTRL0",   "0.8")
    set_var(ws, "V_CTRL1",   "0.8")

    # ── CKB = 0 (ILEQ isolated / M8 gates NOT cross-coupled) ──────────
    print("\n--- CKB = 0V  (ILEQ cross-coupling DISABLED) ---")
    set_var(ws, "CKB", "0")
    run_ac(ws, sess)
    se1_off, se2_off, diff_off = sweep_full(ws, "CKB=0")

    # ── CKB = 0.8 (ILEQ active / M8 gates cross-coupled) ─────────────
    print("\n--- CKB = 0.8V  (ILEQ cross-coupling ENABLED) ---")
    set_var(ws, "CKB", "0.8")
    run_ac(ws, sess)
    se1_on, se2_on, diff_on = sweep_full(ws, "CKB=0.8")

    # ── Delta & summary ───────────────────────────────────────────────
    delta_se = [a - b for a, b in zip(se1_on, se1_off)]

    idx_28 = next((i for i, f in enumerate(FREQS) if abs(f - F_28G) < 0.5e9), None)

    se_off_28  = se1_off[idx_28]  if idx_28 is not None else None
    se_on_28   = se1_on[idx_28]   if idx_28 is not None else None
    dse_28     = delta_se[idx_28] if idx_28 is not None else None
    diff_off_28 = diff_off[idx_28] if idx_28 is not None else None
    diff_on_28  = diff_on[idx_28]  if idx_28 is not None else None

    print("\n" + "="*70)
    print("28 GHz PEAKING RESULT")
    print("="*70)
    print(f"  SE Gain  CKB=0V  : {se_off_28:+.4f} dB")
    print(f"  SE Gain  CKB=0.8V: {se_on_28:+.4f} dB")
    print(f"  ΔGain (SE)        : {dse_28:+.4f} dB   (target: +4.2 dB)")
    print(f"  Diff Gain CKB=0V  : {diff_off_28:+.4f} dB")
    print(f"  Diff Gain CKB=0.8V: {diff_on_28:+.4f} dB")

    tgt = 4.2
    if dse_28 is not None and not np.isnan(dse_28):
        if dse_28 >= 3.5:
            verdict = f"★ PEAKING ACHIEVED! +{dse_28:.2f} dB at 28GHz (target {tgt} dB) ★"
        elif dse_28 >= 1.0:
            verdict = f"◐ Partial peaking +{dse_28:.2f} dB — need to re-check sizing"
        elif dse_28 >= 0.1:
            verdict = f"▲ Weak peaking +{dse_28:.2f} dB — ILEQ path connected but under-driven"
        elif dse_28 <= -0.1:
            verdict = f"▼ Gain DROPS {dse_28:.2f} dB — CKB may be over-loading the input"
        else:
            verdict = f"✗ No peaking: {dse_28:+.2f} dB — check IF CKB controls ILEQ transistor gate"
    else:
        verdict = "UNREADABLE"

    print(f"\n  VERDICT: {verdict}")
    print("="*70)

    # ── Save ──────────────────────────────────────────────────────────
    result = {
        "at_28GHz": {
            "SE_gain_CKB0_dB":    se_off_28,
            "SE_gain_CKB08_dB":   se_on_28,
            "SE_delta_dB":        dse_28,
            "diff_gain_CKB0_dB":  diff_off_28,
            "diff_gain_CKB08_dB": diff_on_28,
        },
        "verdict": verdict,
        "freqs_ghz": [float(f/1e9) for f in FREQS],
        "CKB0_SE_gain_dB":  se1_off,
        "CKB08_SE_gain_dB": se1_on,
        "delta_SE_gain_dB": delta_se,
    }
    OUT_JSON.write_text(json.dumps(result, indent=2), encoding="utf-8")

    # ── Plot ──────────────────────────────────────────────────────────
    fg = np.array([f/1e9 for f in FREQS])
    delta_arr = np.array(delta_se)

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(12, 9), sharex=True)
    fig.suptitle("CKB = 0V vs 0.8V — ILEQ M8 Gate Cross-coupling Peaking", fontsize=13, fontweight="bold")

    ax1.plot(fg, se1_off, "b-",  lw=2,   label="CKB=0V  (ILEQ off)")
    ax1.plot(fg, se1_on,  "r-",  lw=2,   label="CKB=0.8V (ILEQ on)")
    ax1.axvline(28, color="gray", ls="--", lw=1, label="28 GHz")
    if idx_28 is not None:
        ax1.scatter([28], [se_off_28], color="blue",  s=60, zorder=5)
        ax1.scatter([28], [se_on_28],  color="red",   s=60, zorder=5)
        ax1.annotate(f"{se_off_28:.2f} dB", (28, se_off_28), textcoords="offset points",
                     xytext=(-55, -15), fontsize=8, color="blue")
        ax1.annotate(f"{se_on_28:.2f} dB",  (28, se_on_28),  textcoords="offset points",
                     xytext=(5, -15),   fontsize=8, color="red")
    ax1.set_ylabel("SE Gain D_Out/PORT0 (dB)")
    ax1.legend()
    ax1.grid(True, alpha=0.3)
    ax1.set_title("Single-Ended Gain vs Frequency")

    ax2.plot(fg, delta_arr, "g-",  lw=2.5, label="ΔGain (CKB=0.8V − CKB=0V)")
    ax2.axhline(4.2,  color="orange", ls="--", lw=1.5, label="+4.2 dB target")
    ax2.axhline(0,    color="black",  ls=":",  lw=1)
    ax2.axvline(28,   color="gray",   ls="--", lw=1)
    if idx_28 is not None:
        ax2.scatter([28], [dse_28], color="green", s=80, zorder=5)
        ax2.annotate(f"28GHz: {dse_28:+.2f} dB", (28, dse_28),
                     textcoords="offset points", xytext=(8, 5), fontsize=10, color="darkgreen", fontweight="bold")
    ax2.set_xlabel("Frequency (GHz)")
    ax2.set_ylabel("ΔGain (dB)")
    ax2.legend()
    ax2.grid(True, alpha=0.3)
    ax2.set_title("Peaking Δ = ILEQ ON − ILEQ OFF")

    plt.tight_layout()
    plt.savefig(OUT_PNG, dpi=150, bbox_inches="tight")
    plt.close()

    print(f"\nPlot → {OUT_PNG}")
    print(f"JSON → {OUT_JSON}")


if __name__ == "__main__":
    main()
