from __future__ import annotations

import json
import math
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
OUT_JSON = ROOT / "vin_vrep_ileq_scan_result.json"
OUT_PLOT = ROOT / "vin_vrep_ileq_diff_gain_1g_60g.png"

F_START = 1e9
F_STOP = 6e10
NPTS = 301
FREQS = np.logspace(math.log10(F_START), math.log10(F_STOP), NPTS)
F_28G = 2.8e10


def safe_eval(ws, expr: str):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"__error__": str(ex)}


def is_ok(v):
    return not isinstance(v, dict)


def sf(v):
    try:
        return float(v)
    except Exception:
        return None


def sc(v):
    if v is None:
        return None
    try:
        return complex(str(v).replace(" ", ""))
    except Exception:
        return None


def to_json(x):
    if isinstance(x, (str, int, float, bool)) or x is None:
        return x
    if isinstance(x, dict):
        return {str(k): to_json(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [to_json(v) for v in x]
    return str(x)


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


def discover_ctrl(ws):
    raw = safe_eval(ws, "asiGetDesignVarList(asiGetCurrentSession())")
    names = set()
    if isinstance(raw, list):
        for p in raw:
            if isinstance(p, (list, tuple)) and p:
                names.add(str(p[0]))
    c0 = "V_CTRL0" if "V_CTRL0" in names else "ctrl0"
    c1 = "V_CTRL1" if "V_CTRL1" in names else "ctrl1"
    return c0, c1


def read_ac(ws, node: str, f: float):
    v = safe_eval(ws, f'value(v("{node}" ?result "ac") {f:.6e})')
    return None if not is_ok(v) else v


def interp(freqs, vals, f0):
    ok = np.isfinite(vals)
    if np.sum(ok) < 2:
        return None
    return float(np.interp(f0, freqs[ok], vals[ok]))


def main():
    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()
    c0, c1 = discover_ctrl(ws)

    result = {
        "ctrl_vars": [c0, c1],
        "ileq_scan": {},
        "verdict_28g": {},
    }

    fig, axes = plt.subplots(1, 2, figsize=(14, 6))

    for label, v0, v1 in [("00", "0", "0"), ("11", "0.8", "0.8")]:
        print(f"\n--- ctrl={label} ---")
        set_var(ws, c0, v0)
        set_var(ws, c1, v1)
        run_ac(ws, sess)

        # Scan Vin_ILEQ, Vrep_ILEQ across frequencies
        vin_raw_28 = read_ac(ws, "Vin_ILEQ", F_28G)
        vrep_raw_28 = read_ac(ws, "Vrep_ILEQ", F_28G)

        vin_c = sc(vin_raw_28)
        vrep_c = sc(vrep_raw_28)

        vin_db = 20.0 * math.log10(abs(vin_c)) if (vin_c and abs(vin_c) > 0) else np.nan
        vrep_db = 20.0 * math.log10(abs(vrep_c)) if (vrep_c and abs(vrep_c) > 0) else np.nan

        # Compute diff at 28GHz
        if vin_c is not None and vrep_c is not None:
            diff_mag = abs(vin_c - vrep_c)
            diff_db = 20.0 * math.log10(diff_mag) if diff_mag > 0 else np.nan
        else:
            diff_db = np.nan

        # Build full curves
        vin_curve = []
        vrep_curve = []
        diff_curve = []

        for f in FREQS:
            vin_raw = read_ac(ws, "Vin_ILEQ", float(f))
            vrep_raw = read_ac(ws, "Vrep_ILEQ", float(f))

            vin = sc(vin_raw)
            vrep = sc(vrep_raw)

            if vin is not None and abs(vin) > 0:
                vin_curve.append(20.0 * math.log10(abs(vin)))
            else:
                vin_curve.append(np.nan)

            if vrep is not None and abs(vrep) > 0:
                vrep_curve.append(20.0 * math.log10(abs(vrep)))
            else:
                vrep_curve.append(np.nan)

            if vin is not None and vrep is not None:
                diff_mag = abs(vin - vrep)
                if diff_mag > 0:
                    diff_curve.append(20.0 * math.log10(diff_mag))
                else:
                    diff_curve.append(np.nan)
            else:
                diff_curve.append(np.nan)

        vin_arr = np.array(vin_curve)
        vrep_arr = np.array(vrep_curve)
        diff_arr = np.array(diff_curve)

        # Interpolate at 28GHz for more stable read
        vin_28 = interp(FREQS, vin_arr, F_28G)
        vrep_28 = interp(FREQS, vrep_arr, F_28G)
        diff_28 = interp(FREQS, diff_arr, F_28G)

        result["ileq_scan"][label] = {
            "ctrl": {c0: v0, c1: v1},
            "vin_ileq_ac_28g_db": vin_28,
            "vrep_ileq_ac_28g_db": vrep_28,
            "diff_vin_vrep_28g_db": diff_28,
            "vin_ileq_raw_28g": to_json(vin_raw_28),
            "vrep_ileq_raw_28g": to_json(vrep_raw_28),
        }

        print(f"  Vin_ILEQ  @28GHz = {vin_28} dB (raw={vin_raw_28})")
        print(f"  Vrep_ILEQ @28GHz = {vrep_28} dB (raw={vrep_raw_28})")
        print(f"  Diff      @28GHz = {diff_28} dB")

        # Plot both
        f_ghz = FREQS / 1e9
        axes[0].semilogx(f_ghz, vin_arr, lw=2, label=f"Vin_ILEQ  (ctrl {label})")
        axes[0].semilogx(f_ghz, vrep_arr, lw=2, ls="--", label=f"Vrep_ILEQ (ctrl {label})")
        axes[1].semilogx(f_ghz, diff_arr, lw=2.5, label=f"Diff ctrl {label}")

    # Compute delta
    r00 = result["ileq_scan"].get("00", {})
    r11 = result["ileq_scan"].get("11", {})

    diff_00 = sf(r00.get("diff_vin_vrep_28g_db"))
    diff_11 = sf(r11.get("diff_vin_vrep_28g_db"))
    delta_diff = None if (diff_00 is None or diff_11 is None) else (diff_11 - diff_00)

    # Also check individual deltas
    vin_00 = sf(r00.get("vin_ileq_ac_28g_db"))
    vin_11 = sf(r11.get("vin_ileq_ac_28g_db"))
    delta_vin = None if (vin_00 is None or vin_11 is None) else (vin_11 - vin_00)

    # Verdict
    if delta_diff is not None:
        if delta_diff >= 3.5:
            verdict = f"★★ 4.2dB MOMENT: Δ(Vin-Vrep) = {delta_diff:+.2f} dB — TARGET HIT! ★★"
        elif delta_diff >= 1.0:
            verdict = f"STRONG: Δ(Vin-Vrep) = {delta_diff:+.2f} dB (approaching target)"
        elif delta_diff > 0:
            verdict = f"POSITIVE: Δ(Vin-Vrep) = {delta_diff:+.2f} dB (ILEQ now active!)"
        else:
            verdict = f"NO CHANGE / INVERTED: Δ(Vin-Vrep) = {delta_diff:+.2f} dB"
    else:
        verdict = "UNKNOWN"

    result["verdict_28g"] = {
        "diff_28g_ctrl00_db": diff_00,
        "diff_28g_ctrl11_db": diff_11,
        "delta_diff_28g_db": delta_diff,
        "vin_delta_28g_db": delta_vin,
        "verdict": verdict,
    }

    print("\n" + "="*70)
    print("=== VERDICT ===")
    print(f"  Vin_ILEQ - Vrep_ILEQ @28GHz:")
    print(f"    ctrl=00: {diff_00} dB")
    print(f"    ctrl=11: {diff_11} dB")
    print(f"    Δ       = {delta_diff} dB")
    print(f"  {verdict}")
    print("="*70)

    # Finalize plots
    for ax, title in zip(axes, 
                          ["Vin_ILEQ & Vrep_ILEQ Magnitude (dB20|V|)",
                           "Differential |Vin_ILEQ - Vrep_ILEQ| (dB20)"]):
        ax.axvline(28.0, ls="--", lw=1.5, color="red", alpha=0.7, label="28 GHz")
        ax.set_title(title, fontweight="bold")
        ax.set_xlabel("Frequency (GHz)")
        ax.set_ylabel("Magnitude (dB20)")
        ax.grid(True, which="both", alpha=0.3)
        ax.legend(fontsize=9)

    plt.suptitle("Flattened ILEQ: Vin_ILEQ ↔ Vrep_ILEQ Differential Response (1-60GHz)", 
                 fontsize=12, fontweight="bold")
    plt.tight_layout()
    plt.savefig(OUT_PLOT, dpi=180)
    plt.close()

    OUT_JSON.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"\nPlot → {OUT_PLOT}")
    print(f"JSON → {OUT_JSON}")


if __name__ == "__main__":
    main()
