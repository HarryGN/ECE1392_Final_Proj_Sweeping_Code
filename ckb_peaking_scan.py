"""
CKB Peaking Scan: Compare single-ended and differential gain
for CKB=0V (ILEQ isolated) vs CKB=0.8V (ILEQ cross-coupled active).
The lateral transistor bridges L/R M8 gates → input charge neutralization
→ input impedance modification → frequency-dependent peaking at 28GHz.
"""
from __future__ import annotations

import json
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from pathlib import Path
from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
OUT_JSON = ROOT / "ckb_peaking_scan_result.json"
OUT_PNG  = ROOT / "ckb_peaking_gain_1g_60g.png"

F_28G  = 2.8e10
PORT_P = "PORT0:p"            # main AC excitation node
FREQS  = np.arange(1, 61, 1, dtype=float) * 1e9   # 1–60 GHz, 1 GHz step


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


def read_ac(ws, node: str, f: float):
    v = safe_eval(ws, f'value(v("{node}" ?result "ac") {f:.6e})')
    return sc(v) if is_ok(v) else None


def discover_ckb_var(ws):
    """Find the CKB design variable name."""
    raw = safe_eval(ws, "asiGetDesignVarList(asiGetCurrentSession())")
    names = []
    if isinstance(raw, list):
        for p in raw:
            if isinstance(p, (list, tuple)) and p:
                names.append(str(p[0]))
    print(f"  Design variables found: {names}")
    # Preferred candidates
    for candidate in ["CKB", "ckb", "V_CKB", "VCKB", "ctrl_ckb"]:
        if candidate in names:
            return candidate
    # Fallback: look for anything with CK
    for n in names:
        if "CK" in n.upper():
            return n
    return None


def sweep_gain(ws, sess, ctrl_val: str, ckb_var: str, label: str):
    """Set CKB, run AC, sweep all frequencies. Return gain arrays."""
    set_var(ws, ckb_var, ctrl_val)
    run_ac(ws, sess)

    port_ref = read_ac(ws, PORT_P, F_28G)
    port_mag  = abs(port_ref) if port_ref is not None else 0.02  # fallback

    row = {
        "ckb_val": ctrl_val,
        "port_ref_mag": port_mag,
        "freqs_ghz": [],
        "SE_gain_dout_db": [],       # single-ended D_Out / PORT0:p
        "SE_gain_dbout_db": [],
        "diff_mag": [],
        "diff_mag_db": [],
        "diff_gain_db": [],          # (D_Out - DB_Out) / PORT0:p
        "vin_ileq_mag_db": [],
        "vrep_ileq_mag_db": [],
    }

    for f in FREQS:
        dout_c   = read_ac(ws, "D_Out",     f)
        dbout_c  = read_ac(ws, "DB_Out",    f)
        vin_c    = read_ac(ws, "Vin_ILEQ",  f)
        vrep_c   = read_ac(ws, "Vrep_ILEQ", f)

        f_ghz = f / 1e9
        row["freqs_ghz"].append(f_ghz)

        # Single-ended gain
        if dout_c is not None and port_mag > 0:
            se_db = 20 * np.log10(abs(dout_c) / port_mag)
        else:
            se_db = float("nan")
        row["SE_gain_dout_db"].append(float(se_db))

        if dbout_c is not None and port_mag > 0:
            se_db2 = 20 * np.log10(abs(dbout_c) / port_mag)
        else:
            se_db2 = float("nan")
        row["SE_gain_dbout_db"].append(float(se_db2))

        # Differential gain
        if dout_c is not None and dbout_c is not None:
            diff = abs(dout_c - dbout_c)
            diff_db = 20 * np.log10(diff) if diff > 1e-15 else float("-inf")
            diff_gain = 20 * np.log10(diff / port_mag) if diff > 1e-15 else float("-inf")
        else:
            diff = float("nan")
            diff_db = float("nan")
            diff_gain = float("nan")
        row["diff_mag"].append(float(diff) if not np.isnan(diff) else None)
        row["diff_mag_db"].append(float(diff_db))
        row["diff_gain_db"].append(float(diff_gain))

        # ILEQ gate probes
        vin_db  = 20 * np.log10(abs(vin_c))  if (vin_c  is not None and abs(vin_c)  > 1e-15) else float("nan")
        vrep_db = 20 * np.log10(abs(vrep_c)) if (vrep_c is not None and abs(vrep_c) > 1e-15) else float("nan")
        row["vin_ileq_mag_db"].append(float(vin_db))
        row["vrep_ileq_mag_db"].append(float(vrep_db))

        marker = " <-- 28G" if abs(f - F_28G) < 0.5e9 else ""
        print(f"  {f_ghz:5.0f} GHz | SE={se_db:6.2f} dB | Diff={diff_gain:7.2f} dB | Vin={vin_db:6.1f} dB{marker}")

    return row


def main():
    ws   = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()

    print("\n" + "="*70)
    print("CKB Peaking Scan: Input Charge Neutralization via M8 Gate Cross-couple")
    print("="*70)

    # Discover CKB variable
    print("\nDiscovering design variables...")
    ckb_var = discover_ckb_var(ws)
    if ckb_var is None:
        print("ERROR: Cannot find CKB design variable. Trying 'CKB' as default.")
        ckb_var = "CKB"
    print(f"  Using: {ckb_var}")

    # ------------------------------------------------------------------ #
    print(f"\n--- CKB = 0V (ILEQ DISABLED / Isolated) ---")
    row_off = sweep_gain(ws, sess, "0", ckb_var, "CKB=0V")

    print(f"\n--- CKB = 0.8V (ILEQ ENABLED / Cross-coupled) ---")
    row_on  = sweep_gain(ws, sess, "0.8", ckb_var, "CKB=0.8V")

    # ------------------------------------------------------------------ #
    # Compute delta gain at each frequency
    print("\n" + "="*70)
    print("DELTA GAIN (CKB=0.8V − CKB=0V)  →  Peaking signature")
    print("="*70)

    delta_se   = []
    delta_diff = []
    freqs_ghz  = row_off["freqs_ghz"]

    for i, fg in enumerate(freqs_ghz):
        se0   = row_off["SE_gain_dout_db"][i]
        se1   = row_on["SE_gain_dout_db"][i]
        d0    = row_off["diff_gain_db"][i]
        d1    = row_on["diff_gain_db"][i]

        dse   = se1 - se0 if (not np.isnan(se0) and not np.isnan(se1)) else float("nan")
        dd    = d1 - d0   if (not np.isnan(d0)  and not np.isnan(d1))  else float("nan")

        delta_se.append(float(dse))
        delta_diff.append(float(dd))

        marker = " <-- 28G  ★" if abs(fg - 28) < 0.5 else ""
        print(f"  {fg:5.0f} GHz | ΔSE={dse:+6.2f} dB | ΔDiff={dd:+7.2f} dB{marker}")

    # 28 GHz summary
    idx_28 = next((i for i, fg in enumerate(freqs_ghz) if abs(fg - 28) < 0.5), None)
    se_28_off  = row_off["SE_gain_dout_db"][idx_28]   if idx_28 is not None else None
    se_28_on   = row_on["SE_gain_dout_db"][idx_28]    if idx_28 is not None else None
    dse_28     = delta_se[idx_28]                     if idx_28 is not None else None
    difg_28_off= row_off["diff_gain_db"][idx_28]      if idx_28 is not None else None
    difg_28_on = row_on["diff_gain_db"][idx_28]       if idx_28 is not None else None
    dd_28      = delta_diff[idx_28]                   if idx_28 is not None else None

    print("\n" + "="*70)
    print("28 GHz PEAKING VERDICT")
    print("="*70)
    print(f"  SE Gain  CKB=0V  : {se_28_off:+.2f} dB")
    print(f"  SE Gain  CKB=0.8V: {se_28_on:+.2f} dB")
    print(f"  SE ΔGain          : {dse_28:+.2f} dB  (target: +4.2 dB)")
    print(f"  Diff Gain CKB=0V  : {difg_28_off:+.2f} dB")
    print(f"  Diff Gain CKB=0.8V: {difg_28_on:+.2f} dB")
    print(f"  Diff ΔGain         : {dd_28:+.2f} dB")

    if dse_28 is not None and not np.isnan(dse_28):
        if dse_28 >= 3.5:
            verdict = f"★ PEAKING ACHIEVED! +{dse_28:.2f} dB at 28GHz ★"
        elif dse_28 >= 1.0:
            verdict = f"◐ Partial peaking: +{dse_28:.2f} dB (target +4.2 dB)"
        else:
            verdict = f"✗ Insufficient peaking: {dse_28:+.2f} dB"
    else:
        verdict = "UNREADABLE (gains identical or not available)"

    print(f"\n  VERDICT: {verdict}")
    print("="*70)

    # ------------------------------------------------------------------ #
    # Save results
    result = {
        "ckb_var": ckb_var,
        "ckb_off": row_off,
        "ckb_on":  row_on,
        "delta_se_gain_db":   delta_se,
        "delta_diff_gain_db": delta_diff,
        "at_28GHz": {
            "SE_gain_off_dB":   se_28_off,
            "SE_gain_on_dB":    se_28_on,
            "SE_delta_dB":      dse_28,
            "diff_gain_off_dB": difg_28_off,
            "diff_gain_on_dB":  difg_28_on,
            "diff_delta_dB":    dd_28,
        },
        "verdict": verdict,
    }
    OUT_JSON.write_text(json.dumps(result, indent=2), encoding="utf-8")

    # ------------------------------------------------------------------ #
    # Plot
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(11, 9), sharex=True)
    fig.suptitle("CKB Peaking: Input Charge Neutralization via M8 Gate Cross-couple", fontsize=13)

    fg = np.array(freqs_ghz)

    # Top: Single-ended gain for both states
    ax1.plot(fg, row_off["SE_gain_dout_db"], "b-",  lw=2,   label="CKB=0V  (ILEQ off)")
    ax1.plot(fg, row_on["SE_gain_dout_db"],  "r-",  lw=2,   label="CKB=0.8V (ILEQ on)")
    ax1.axvline(28, color="gray", ls="--", lw=1, label="28 GHz")
    ax1.set_ylabel("SE Gain: D_Out/PORT0 (dB)")
    ax1.legend()
    ax1.grid(True, alpha=0.3)
    ax1.set_title("Single-Ended Gain vs Frequency")

    # Bottom: Delta gain
    delta_se_arr = np.array([x if not np.isnan(x) else 0 for x in delta_se])
    ax2.plot(fg, delta_se_arr, "g-", lw=2.5, label="ΔGain = CKB=0.8V − CKB=0V")
    ax2.axhline(4.2,  color="orange", ls="--", lw=1.5, label="+4.2 dB target")
    ax2.axhline(0,    color="black",  ls=":",  lw=1)
    ax2.axvline(28,   color="gray",   ls="--", lw=1, label="28 GHz")
    ax2.set_xlabel("Frequency (GHz)")
    ax2.set_ylabel("ΔGain (dB)")
    ax2.legend()
    ax2.grid(True, alpha=0.3)
    ax2.set_title("Peaking Delta (ILEQ Enabled − Disabled)")

    plt.tight_layout()
    plt.savefig(OUT_PNG, dpi=150, bbox_inches="tight")
    plt.close()

    print(f"\nPlot → {OUT_PNG}")
    print(f"JSON → {OUT_JSON}")


if __name__ == "__main__":
    main()
