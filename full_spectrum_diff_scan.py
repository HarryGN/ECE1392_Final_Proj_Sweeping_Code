from __future__ import annotations

import json
import numpy as np
from pathlib import Path
from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
OUT = ROOT / "full_spectrum_diff_scan.json"


def safe_eval(ws, expr: str):
    try:
        return ws["evalstring"](expr)
    except Exception:
        return None


def is_ok(v):
    return not isinstance(v, dict) and v is not None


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
    return None if not is_ok(v) else v


def main():
    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()

    print("\n" + "="*70)
    print("Full Spectrum Differential Gain Scan (1-60 GHz @ 1 GHz step)")
    print("="*70)

    set_var(ws, "V_CTRL0", "0.8")
    set_var(ws, "V_CTRL1", "0.8")
    run_ac(ws, sess)

    freqs = np.arange(1, 61, 1) * 1e9  # 1 to 60 GHz, 1 GHz step
    results = []

    for f in freqs:
        dout = read_ac(ws, "D_Out", f)
        dbout = read_ac(ws, "DB_Out", f)

        dout_c = sc(dout)
        dbout_c = sc(dbout)

        if dout_c is not None and dbout_c is not None:
            diff = abs(dout_c - dbout_c)
            diff_db = 20 * np.log10(diff) if diff > 1e-12 else -np.inf
            results.append({
                "freq_ghz": f / 1e9,
                "dout_mag": abs(dout_c),
                "dbout_mag": abs(dbout_c),
                "diff_mag": diff,
                "diff_db": float(diff_db),
            })
            marker = " <--" if f == 28e9 else ""
            print(f"  {f/1e9:5.0f} GHz: D_Out={abs(dout_c):.6f}, DB_Out={abs(dbout_c):.6f}, Diff={diff:.6f} ({diff_db:7.2f} dB){marker}")
        else:
            print(f"  {f/1e9:5.0f} GHz: UNREADABLE")

    # Find peak differential
    valid_results = [r for r in results if not np.isinf(r.get("diff_db", -np.inf))]
    if valid_results:
        peak_result = max(valid_results, key=lambda x: x["diff_db"])
        print(f"\n>>> Peak Differential: {peak_result['diff_db']:.2f} dB @ {peak_result['freq_ghz']:.0f} GHz")

    result_obj = {
        "scan": results,
        "peak_differential_db": peak_result["diff_db"] if valid_results else None,
        "peak_frequency_ghz": peak_result["freq_ghz"] if valid_results else None,
        "verdict": "PEAKING PRESENT" if valid_results and max([r["diff_db"] for r in valid_results] or [-np.inf]) > 0.5 else "NO PEAKING",
    }

    OUT.write_text(json.dumps(result_obj, indent=2), encoding="utf-8")
    print(f"\nResult → {OUT}")
    print("="*70)


if __name__ == "__main__":
    main()
