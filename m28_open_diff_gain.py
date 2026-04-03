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
OUT_JSON = ROOT / "m28_open_diff_gain_result.json"
OUT_PLOT = ROOT / "m28_open_diff_gain_1g_60g.png"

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
        "m28_open_scan": {},
        "verdict_28g": {},
    }

    fig, ax = plt.subplots(figsize=(10, 6))

    for label, v0, v1 in [("00", "0", "0"), ("11", "0.8", "0.8")]:
        print(f"\n--- ctrl={label} ---")
        set_var(ws, c0, v0)
        set_var(ws, c1, v1)
        run_ac(ws, sess)

        # Scan D_Out, DB_Out across all frequencies
        diff_gain_db = []
        d_out_vals = []
        db_out_vals = []

        for f in FREQS:
            d_raw = read_ac(ws, "D_Out", float(f))
            db_raw = read_ac(ws, "DB_Out", float(f))

            d_c = sc(d_raw)
            db_c = sc(db_raw)

            d_out_vals.append(d_c)
            db_out_vals.append(db_c)

            if d_c is not None and db_c is not None:
                diff_mag = abs(d_c - db_c)
                if diff_mag > 0:
                    diff_gain_db.append(20.0 * math.log10(diff_mag))
                else:
                    diff_gain_db.append(np.nan)
            else:
                diff_gain_db.append(np.nan)

        diff_curve = np.array(diff_gain_db)
        diff_28 = interp(FREQS, diff_curve, F_28G)

        # Sample point at 28GHz for raw data
        d_raw_28 = read_ac(ws, "D_Out", F_28G)
        db_raw_28 = read_ac(ws, "DB_Out", F_28G)

        result["m28_open_scan"][label] = {
            "ctrl": {c0: v0, c1: v1},
            "diff_gain_28g_db": diff_28,
            "d_out_ac_28g": to_json(d_raw_28),
            "db_out_ac_28g": to_json(db_raw_28),
        }

        f_ghz = FREQS / 1e9
        ax.semilogx(f_ghz, diff_curve, lw=2.5, label=f"ctrl {label}")
        print(f"  Diff gain @28GHz = {diff_28} dB")

    # Compute delta
    r00 = result["m28_open_scan"].get("00", {})
    r11 = result["m28_open_scan"].get("11", {})

    g00 = sf(r00.get("diff_gain_28g_db"))
    g11 = sf(r11.get("diff_gain_28g_db"))
    delta_g = None if (g00 is None or g11 is None) else g11 - g00

    # Verdict
    if delta_g is not None:
        if delta_g >= 3.5:
            verdict = f"★★ 4.2dB MOMENT: Δ G = {delta_g:+.2f} dB — TARGET HIT! ★★"
        elif delta_g >= 1.0:
            verdict = f"STRONG: Δ G = {delta_g:+.2f} dB (approaching +4.2 dB target)"
        elif delta_g > 0:
            verdict = f"POSITIVE: Δ G = {delta_g:+.2f} dB (M28 is now active!)"
        else:
            verdict = f"FLAT/INVERTED: Δ G = {delta_g:+.2f} dB"
    else:
        verdict = "UNKNOWN"

    result["verdict_28g"] = {
        "diff_gain_00_28g_db": g00,
        "diff_gain_11_28g_db": g11,
        "delta_g_28g_db": delta_g,
        "verdict": verdict,
    }

    print("\n" + "="*60)
    print("=== VERDICT ===")
    print(f"  Diff Gain @28GHz:")
    print(f"    ctrl=00: {g00} dB")
    print(f"    ctrl=11: {g11} dB")
    print(f"    ΔG      = {delta_g} dB")
    print(f"  {verdict}")
    print("="*60)

    # Finalize plot
    ax.axvline(28.0, ls="--", lw=1.5, color="red", alpha=0.7, label="28 GHz")
    ax.set_title("M28 Open: Differential Gain |D_Out - DB_Out| (1-60GHz)", fontsize=12, fontweight="bold")
    ax.set_xlabel("Frequency (GHz)")
    ax.set_ylabel("Magnitude (dB20)")
    ax.grid(True, which="both", alpha=0.3)
    ax.legend(fontsize=10)
    plt.tight_layout()
    plt.savefig(OUT_PLOT, dpi=180)
    plt.close()

    OUT_JSON.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"\nPlot → {OUT_PLOT}")
    print(f"JSON → {OUT_JSON}")


if __name__ == "__main__":
    main()
