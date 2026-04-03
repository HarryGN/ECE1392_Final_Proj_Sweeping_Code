"""
112G ILEQ Ultimate Harvest — SBD Architecture Final Verification
- Right side (Replica) now has 50Ω to GND (correct DC mirror)
- CKB=0 (Evaluation/amplification state)
- Differential output: 20*log10(|V(D_Out) - V(DB_Out)|)
- Target: +4.2 dB peaking at 28 GHz vs 1 GHz baseline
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
OUT_JSON = ROOT / "ileq_ultimate_harvest.json"
OUT_PNG  = ROOT / "ileq_ultimate_harvest.png"

F28  = 2.8e10
FREQS = np.arange(1, 61, 1, dtype=float) * 1e9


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


def set_var(ws, name, value):
    E(ws, f'asiSetDesignVarVal(asiGetCurrentSession() "{name}" "{value}")')


def run_ac(ws, sess):
    E(ws, "asiGenerateNetlist(asiGetCurrentSession())")
    try:
        ws["asiNetlist"](sess)
    except Exception:
        pass
    ws["asiRunSimulation"](sess)


def read_dc(ws, node):
    for res in ["dcOp", "tranOp"]:
        r = E(ws, f'value(v("{node}" ?result "{res}") 0)')
        if ok(r):
            return float(str(r))
    return None


def read_ac_c(ws, node, f):
    r = E(ws, f'value(v("{node}" ?result "ac") {f:.6e})')
    if ok(r):
        return sc(r)
    return None


def main():
    ws   = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()
    result = {}

    # ── Set CKB=0 (Evaluation/amplification state) ────────────────────
    set_var(ws, "CKB", "0")

    print("\n" + "="*70)
    print("112G ILEQ ULTIMATE HARVEST — SBD Architecture")
    print("="*70)

    # ── STEP 1: Run simulation ─────────────────────────────────────────
    print("\n>>> Running simulation (CKB=0, Evaluation state)...")
    run_ac(ws, sess)
    print(">>> Done.")

    # ── STEP 2: Pre-Flight DC Check ────────────────────────────────────
    print("\n" + "─"*70)
    print("STEP 1 — DC Pre-Flight Check")
    print("─"*70)

    dc_pad = read_dc(ws, "OUT_PAD")
    dc_rep = read_dc(ws, "OUT_REP")
    dc_vin = read_dc(ws, "Vin_ILEQ")
    dc_vrep= read_dc(ws, "Vrep_ILEQ")
    dc_dout= read_dc(ws, "D_Out")
    dc_dbout=read_dc(ws, "DB_Out")

    print(f"  OUT_PAD   DC = {dc_pad:.6f} V" if dc_pad  is not None else "  OUT_PAD   DC = UNREADABLE")
    print(f"  OUT_REP   DC = {dc_rep:.6f} V" if dc_rep  is not None else "  OUT_REP   DC = UNREADABLE")
    print(f"  Vin_ILEQ  DC = {dc_vin:.6f} V"  if dc_vin  is not None else "  Vin_ILEQ  DC = UNREADABLE")
    print(f"  Vrep_ILEQ DC = {dc_vrep:.6f} V" if dc_vrep is not None else "  Vrep_ILEQ DC = UNREADABLE")
    print(f"  D_Out     DC = {dc_dout:.6f} V"  if dc_dout is not None else "  D_Out     DC = UNREADABLE")
    print(f"  DB_Out    DC = {dc_dbout:.6f} V" if dc_dbout is not None else "  DB_Out    DC = UNREADABLE")

    # DC balance check
    if dc_pad is not None and dc_rep is not None:
        dc_diff = abs(dc_pad - dc_rep)
        in_range = (0.3 <= dc_pad <= 0.45) and (0.3 <= dc_rep <= 0.45)
        balanced = dc_diff < 0.03
        print(f"\n  DC mismatch |OUT_PAD - OUT_REP| = {dc_diff*1000:.2f} mV")
        if in_range and balanced:
            print("  ✓ DC BALANCE OK — both nodes in 0.3~0.45V, mismatch < 30mV")
            dc_verdict = "BALANCED"
        elif in_range:
            print(f"  △ Both in range but mismatch = {dc_diff*1000:.1f} mV")
            dc_verdict = f"PARTIAL ({dc_diff*1000:.1f}mV mismatch)"
        else:
            print(f"  ✗ DC NOT balanced: PAD={dc_pad:.4f}V, REP={dc_rep:.4f}V")
            dc_verdict = f"UNBALANCED (PAD={dc_pad:.3f}V, REP={dc_rep:.3f}V)"
    else:
        dc_verdict = "UNREADABLE"

    result["dc_preflight"] = {
        "OUT_PAD_V":   dc_pad,
        "OUT_REP_V":   dc_rep,
        "Vin_ILEQ_V":  dc_vin,
        "Vrep_ILEQ_V": dc_vrep,
        "D_Out_V":     dc_dout,
        "DB_Out_V":    dc_dbout,
        "verdict":     dc_verdict,
    }

    # ── STEP 3: Differential AC Sweep ─────────────────────────────────
    print("\n" + "─"*70)
    print("STEP 2 — Differential AC Sweep (1~60 GHz)")
    print("─"*70)

    # Read PORT0 reference
    port_c = read_ac_c(ws, "PORT0:p", F28)
    port_mag = abs(port_c) if port_c is not None else None

    freqs_ghz = []
    diff_db_arr = []
    dout_db_arr = []
    dbout_db_arr = []

    for f in FREQS:
        fg = f / 1e9
        d_c  = read_ac_c(ws, "D_Out",  f)
        db_c = read_ac_c(ws, "DB_Out", f)

        if d_c is not None and db_c is not None:
            diff_v   = abs(d_c - db_c)
            se_dout  = 20*np.log10(abs(d_c))  if abs(d_c)  > 1e-15 else float("nan")
            se_dbout = 20*np.log10(abs(db_c)) if abs(db_c) > 1e-15 else float("nan")
            diff_db  = 20*np.log10(diff_v)    if diff_v    > 1e-15 else float("nan")
        else:
            se_dout = se_dbout = diff_db = float("nan")

        freqs_ghz.append(fg)
        diff_db_arr.append(float(diff_db))
        dout_db_arr.append(float(se_dout))
        dbout_db_arr.append(float(se_dbout))

        marker = "  ← 28G" if abs(fg - 28) < 0.5 else ""
        print(f"  {fg:5.0f} GHz | D_Out={se_dout:+7.3f} dB | DB_Out={se_dbout:+7.3f} dB | Diff={diff_db:+7.3f} dB{marker}")

    result["ac_sweep"] = {
        "freqs_ghz":    freqs_ghz,
        "D_Out_dB":     dout_db_arr,
        "DB_Out_dB":    dbout_db_arr,
        "diff_abs_dB":  diff_db_arr,
    }

    # ── STEP 4: 4.2 dB Peaking Check ──────────────────────────────────
    print("\n" + "─"*70)
    print("STEP 3 — Peaking Lock-In (1 GHz baseline vs 28 GHz)")
    print("─"*70)

    def get_at(arr, target_ghz):
        idx = next((i for i, fg in enumerate(freqs_ghz) if abs(fg - target_ghz) < 0.5), None)
        return arr[idx] if idx is not None else None

    # Use single-ended D_Out for peaking (most reliable with single-ended input)
    g_1g  = get_at(dout_db_arr, 1)
    g_28g = get_at(dout_db_arr, 28)
    diff_1g  = get_at(diff_db_arr, 1)
    diff_28g = get_at(diff_db_arr, 28)

    se_delta   = (g_28g  - g_1g)  if (g_1g  is not None and g_28g  is not None and not np.isnan(g_1g)  and not np.isnan(g_28g))  else None
    diff_delta = (diff_28g - diff_1g) if (diff_1g is not None and diff_28g is not None and not np.isnan(diff_1g) and not np.isnan(diff_28g)) else None

    print(f"\n  Single-ended D_Out:")
    print(f"    @ 1  GHz = {g_1g:+.4f} dB")
    print(f"    @ 28 GHz = {g_28g:+.4f} dB")
    print(f"    ΔGain(28G-1G) = {se_delta:+.4f} dB")

    print(f"\n  Differential |D_Out - DB_Out|:")
    print(f"    @ 1  GHz = {diff_1g:+.4f} dB")
    print(f"    @ 28 GHz = {diff_28g:+.4f} dB")
    print(f"    ΔGain(28G-1G) = {diff_delta:+.4f} dB")

    print("\n" + "="*70)
    print("★  THE ISSCC MOMENT  ★")
    print("="*70)

    target = 4.2
    for label, delta in [("SE", se_delta), ("Differential", diff_delta)]:
        if delta is not None and not np.isnan(delta):
            if delta >= target - 0.5:
                verdict = f"★ SUCCESS: {label} ΔGain = {delta:+.2f} dB ≈ +{target} dB PEAKING ACHIEVED ★"
            elif delta >= 2.0:
                verdict = f"◐ PARTIAL: {label} ΔGain = {delta:+.2f} dB (target +{target} dB)"
            elif delta > 0:
                verdict = f"▲ WEAK: {label} ΔGain = {delta:+.2f} dB — signal present but below target"
            else:
                verdict = f"✗ NONE: {label} ΔGain = {delta:+.2f} dB — no frequency-dependent gain"
        else:
            verdict = f"? {label}: unreadable"
        print(f"  {verdict}")

    print("="*70)

    result["peaking"] = {
        "SE_1GHz_dB":     g_1g,
        "SE_28GHz_dB":    g_28g,
        "SE_delta_dB":    se_delta,
        "diff_1GHz_dB":   diff_1g,
        "diff_28GHz_dB":  diff_28g,
        "diff_delta_dB":  diff_delta,
        "target_dB":      target,
    }

    # ── Plot ──────────────────────────────────────────────────────────
    fg_arr = np.array(freqs_ghz)
    d_arr  = np.array(dout_db_arr)
    db_arr = np.array(dbout_db_arr)
    di_arr = np.array(diff_db_arr)

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(12, 9), sharex=True)
    fig.suptitle("112G ILEQ — SBD Architecture AC Response (CKB=0, Evaluation)", fontsize=13, fontweight="bold")

    # Top: SE and diff
    ax1.plot(fg_arr, d_arr,  "b-",  lw=2, label="D_Out (SE)")
    ax1.plot(fg_arr, db_arr, "r--", lw=2, label="DB_Out (SE)")
    if not np.all(np.isnan(di_arr)):
        ax1.plot(fg_arr, di_arr, "g-", lw=2, label="|D_Out − DB_Out|")
    ax1.axvline(28, color="gray", ls="--", lw=1, label="28 GHz")
    ax1.set_ylabel("AC Magnitude (dB)")
    ax1.legend()
    ax1.grid(True, alpha=0.3)
    ax1.set_title("AC Response: D_Out, DB_Out, and Differential")

    # Bottom: SE relative to 1 GHz (peaking shape)
    if g_1g is not None and not np.isnan(g_1g):
        d_norm  = d_arr  - g_1g
        ax2.plot(fg_arr, d_norm,  "b-",  lw=2, label="D_Out − (1GHz baseline)")
    if diff_1g is not None and not np.isnan(diff_1g):
        di_norm = di_arr - diff_1g
        if not np.all(np.isnan(di_norm)):
            ax2.plot(fg_arr, di_norm, "g-", lw=2, label="|Diff| − (1GHz baseline)")

    ax2.axhline(4.2, color="orange", ls="--", lw=1.5, label="+4.2 dB target")
    ax2.axhline(0,   color="black",  ls=":",  lw=1)
    ax2.axvline(28,  color="gray",   ls="--", lw=1)

    if se_delta is not None and not np.isnan(se_delta):
        ax2.scatter([28], [se_delta], color="blue", s=80, zorder=5)
        ax2.annotate(f"28G: {se_delta:+.2f} dB", (28, se_delta),
                     textcoords="offset points", xytext=(8, 5), fontsize=10,
                     color="navy", fontweight="bold")

    ax2.set_xlabel("Frequency (GHz)")
    ax2.set_ylabel("ΔGain vs 1 GHz (dB)")
    ax2.legend()
    ax2.grid(True, alpha=0.3)
    ax2.set_title("Peaking Shape (normalized to 1 GHz baseline)")

    plt.tight_layout()
    plt.savefig(OUT_PNG, dpi=150, bbox_inches="tight")
    plt.close()

    OUT_JSON.write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
    print(f"\nPlot → {OUT_PNG}")
    print(f"JSON → {OUT_JSON}")


if __name__ == "__main__":
    main()
