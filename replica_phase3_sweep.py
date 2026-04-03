"""
Phase 3: Extended + asymmetric sweep.

From Phase 1+2 findings:
- PAD pp max ≈ 0.30V with nfin_MAIN=nfin_MAIN_BTM=20 (limited by lossy channel)
- REP pp min ≈ 0.40V (nfin_REP=2, nfin_REP_BTM=20)
- Need: PAD range ⊇ REP range
- Best PAD: [-0.093, 0.202] with nfin_MAIN=20
- Best REP:  [-0.246, 0.151] with nfin_REP=2, nfin_REP_BTM=20
  → REP low (-0.246) is 0.153 below PAD low (-0.093)  ← BIG GAP
  → REP high (0.151) is 0.051 below PAD high (0.202)  ← already OK!

Strategy: Need to push PAD low more negative (wider negative swing)
- Try very large nfin_MAIN values (30, 40, 50, 60, 80)
- Try asymmetric: large nfin_MAIN_BTM with smaller nfin_MAIN to bias
  the output lower
- Try small nfin_REP (2) + large nfin_REP_BTM (16-20) for minimum REP swing

Also: varying nfin_MAIN_BTM independently from nfin_MAIN could shift the
PAD waveform's center downward, helping cover the negative REP excursion.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np
from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
OUT_JSON = ROOT / "replica_phase3_result.json"

T_STOP = 3.0e-9
T_WIN_LO = 0.0
T_WIN_HI = 0.7e-9
N_SAMPLES = 71
ERRPRESET = "moderate"

PAD_NODE = "TX_0_OUT_PAD"
REP_NODE = "TX_0_OUT_REP"


def E(ws, expr: str):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"__error__": str(ex)}


def is_ok(v):
    return v is not None and not isinstance(v, dict) and v != "nil"


def set_var(ws, name: str, value):
    E(ws, f'asiSetDesignVarVal(asiGetCurrentSession() "{name}" "{value}")')


def get_var(ws, name: str):
    return E(ws, f'asiGetDesignVarVal(asiGetCurrentSession() "{name}")')


def configure_tran(ws, t_stop_s: float, errpreset: str):
    E(ws, f'asiChangeAnalysis(asiGetCurrentSession() ?name \'tran ?enable t ?stop "{t_stop_s:.6e}" ?errpreset \'{errpreset})')


def run_sim(ws, sess) -> bool:
    E(ws, "asiGenerateNetlist(asiGetCurrentSession())")
    ws["asiRunSimulation"](sess)
    for _ in range(90):
        p = E(ws, f'value(v("{PAD_NODE}" ?result "tran") {T_STOP:.6e})')
        if is_ok(p):
            return True
        time.sleep(0.5)
    return False


def measure_swing(ws, node: str, times: np.ndarray) -> dict:
    values = []
    for t in times:
        v = E(ws, f'value(v("{node}" ?result "tran") {t:.6e})')
        try:
            values.append(float(str(v)) if is_ok(v) else np.nan)
        except Exception:
            values.append(np.nan)
    arr = np.asarray(values, dtype=float)
    good = arr[np.isfinite(arr)]
    if good.size == 0:
        return {"low": None, "high": None, "pp": None}
    low = float(np.min(good))
    high = float(np.max(good))
    return {"low": low, "high": high, "pp": high - low}


def main():
    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()

    # Save originals
    orig = {}
    for name in ["nfin_MAIN", "nfin_MAIN_BTM", "nfin_REP", "nfin_REP_BTM"]:
        orig[name] = get_var(ws, name)
    print(f"[INFO] Originals: {orig}")

    configure_tran(ws, T_STOP, ERRPRESET)
    times = np.linspace(T_WIN_LO, T_WIN_HI, N_SAMPLES)

    # ======================================================================
    # Part A: Extended nfin_MAIN sweep (symmetric, larger values)
    # ======================================================================
    print("\n" + "=" * 80)
    print("PART A: Extended nfin_MAIN sweep (symmetric, larger values)")
    print("=" * 80)

    set_var(ws, "nfin_REP", "2")
    set_var(ws, "nfin_REP_BTM", "20")

    extended_main = [20, 30, 40, 50, 60, 80]
    for nm in extended_main:
        set_var(ws, "nfin_MAIN", str(nm))
        set_var(ws, "nfin_MAIN_BTM", str(nm))
        ok = run_sim(ws, sess)
        if not ok:
            print(f"  nfin_MAIN={nm:2d} => FAILED")
            continue
        pad = measure_swing(ws, PAD_NODE, times)
        rep = measure_swing(ws, REP_NODE, times)
        contained = (rep['low'] is not None and pad['low'] is not None
                     and rep['low'] >= pad['low'] and rep['high'] <= pad['high'])
        flag = "OK" if contained else "MISS"
        mlo = rep['low'] - pad['low'] if pad['low'] is not None and rep['low'] is not None else None
        mhi = pad['high'] - rep['high'] if pad['high'] is not None and rep['high'] is not None else None
        print(f"  nfin_MAIN={nm:3d} => PAD=[{pad['low']:.4f},{pad['high']:.4f}] pp={pad['pp']:.4f}"
              f"  REP=[{rep['low']:.4f},{rep['high']:.4f}] pp={rep['pp']:.4f}"
              f"  mLo={mlo:+.4f} mHi={mhi:+.4f} [{flag}]")

    # ======================================================================
    # Part B: Asymmetric nfin_MAIN vs nfin_MAIN_BTM
    # Goal: large nfin_MAIN_BTM pulls PAD low more negative
    # ======================================================================
    print("\n" + "=" * 80)
    print("PART B: Asymmetric nfin_MAIN / nfin_MAIN_BTM")
    print("=" * 80)

    set_var(ws, "nfin_REP", "2")
    set_var(ws, "nfin_REP_BTM", "20")

    # Keep nfin_MAIN moderate, push nfin_MAIN_BTM high
    asym_grid = [
        # (nfin_MAIN, nfin_MAIN_BTM)
        (20, 2),   (20, 4),   (20, 8),   (20, 12),  (20, 16),
        (20, 20),  (20, 30),  (20, 40),  (20, 50),
        (30, 20),  (30, 30),  (30, 40),  (30, 50),
        (40, 20),  (40, 30),  (40, 40),  (40, 50),
        (50, 20),  (50, 30),  (50, 40),  (50, 50),
        (60, 20),  (60, 40),  (60, 60),
        (80, 40),  (80, 60),  (80, 80),
        # Also try large BTM with small MAIN
        (10, 40),  (10, 50),  (10, 60),
        (8, 40),   (8, 50),   (8, 60),
        (6, 40),   (6, 50),   (6, 60),
    ]

    results = []
    total_b = len(asym_grid)
    for i, (nm, nb) in enumerate(asym_grid, 1):
        set_var(ws, "nfin_MAIN", str(nm))
        set_var(ws, "nfin_MAIN_BTM", str(nb))
        ok = run_sim(ws, sess)
        if not ok:
            print(f"  [{i}/{total_b}] M={nm:3d} BTM={nb:3d} => FAILED")
            continue
        pad = measure_swing(ws, PAD_NODE, times)
        rep = measure_swing(ws, REP_NODE, times)
        if pad['low'] is None or rep['low'] is None:
            print(f"  [{i}/{total_b}] M={nm:3d} BTM={nb:3d} => No data")
            continue

        contained = rep['low'] >= pad['low'] and rep['high'] <= pad['high']
        mlo = rep['low'] - pad['low']
        mhi = pad['high'] - rep['high']
        flag = "OK" if contained else "MISS"
        print(f"  [{i}/{total_b}] M={nm:3d} BTM={nb:3d}"
              f" => PAD=[{pad['low']:.4f},{pad['high']:.4f}] REP=[{rep['low']:.4f},{rep['high']:.4f}]"
              f" mLo={mlo:+.4f} mHi={mhi:+.4f} [{flag}]")

        results.append({
            "nfin_MAIN": nm, "nfin_MAIN_BTM": nb,
            "nfin_REP": 2, "nfin_REP_BTM": 20,
            "PAD": pad, "REP": rep,
            "contained": contained, "margin_low": mlo, "margin_high": mhi,
        })

    # ======================================================================
    # Part C: If any OK found, do a fine REP sweep around it
    # ======================================================================
    passing = [r for r in results if r.get("contained")]
    if passing:
        print(f"\n{'='*80}")
        print(f"PART C: {len(passing)} contained points found! Fine-tuning REP...")
        print(f"{'='*80}")
        # Pick the best passing point
        best_pass = max(passing, key=lambda r: min(r['margin_low'], r['margin_high']))
        nm = best_pass['nfin_MAIN']
        nb = best_pass['nfin_MAIN_BTM']
        set_var(ws, "nfin_MAIN", str(nm))
        set_var(ws, "nfin_MAIN_BTM", str(nb))

        rep_grid = [(r, b) for r in [2, 3, 4, 6] for b in [12, 16, 20, 24, 30]]
        for nrep, nbtm in rep_grid:
            set_var(ws, "nfin_REP", str(nrep))
            set_var(ws, "nfin_REP_BTM", str(nbtm))
            ok = run_sim(ws, sess)
            if not ok:
                continue
            pad = measure_swing(ws, PAD_NODE, times)
            rep = measure_swing(ws, REP_NODE, times)
            if pad['low'] is None or rep['low'] is None:
                continue
            contained = rep['low'] >= pad['low'] and rep['high'] <= pad['high']
            mlo = rep['low'] - pad['low']
            mhi = pad['high'] - rep['high']
            flag = "OK" if contained else "MISS"
            print(f"  M={nm} BTM={nb} REP={nrep} RBTM={nbtm}"
                  f" => mLo={mlo:+.4f} mHi={mhi:+.4f} [{flag}]")
            results.append({
                "nfin_MAIN": nm, "nfin_MAIN_BTM": nb,
                "nfin_REP": nrep, "nfin_REP_BTM": nbtm,
                "PAD": pad, "REP": rep,
                "contained": contained, "margin_low": mlo, "margin_high": mhi,
            })

    # ======================================================================
    # Restore & Report
    # ======================================================================
    for k, v in orig.items():
        set_var(ws, k, str(v))
    E(ws, "asiGenerateNetlist(asiGetCurrentSession())")

    all_sorted = sorted(results, key=lambda r: (
        0 if r.get("contained") else 1,
        -min(r.get("margin_low", -999), r.get("margin_high", -999)) if r.get("contained")
        else abs(min(r.get("margin_low", 0), 0)) + abs(min(r.get("margin_high", 0), 0))
    ))

    passing_final = [r for r in results if r.get("contained")]
    best = all_sorted[0] if all_sorted else None

    print(f"\n{'='*80}")
    print(f"FINAL: {len(results)} points, {len(passing_final)} contained")
    if best:
        flag = "CONTAINED" if best.get("contained") else "NOT CONTAINED"
        print(f"Best: nfin_MAIN={best['nfin_MAIN']}, nfin_MAIN_BTM={best['nfin_MAIN_BTM']},"
              f" nfin_REP={best['nfin_REP']}, nfin_REP_BTM={best['nfin_REP_BTM']}")
        print(f"  PAD=[{best['PAD']['low']:.4f}, {best['PAD']['high']:.4f}] pp={best['PAD']['pp']:.4f}")
        print(f"  REP=[{best['REP']['low']:.4f}, {best['REP']['high']:.4f}] pp={best['REP']['pp']:.4f}")
        print(f"  margin_low={best['margin_low']:+.4f} margin_high={best['margin_high']:+.4f} [{flag}]")

        if best.get("contained"):
            print(f"\n*** SETTING BEST VALUES IN ADE ***")
            set_var(ws, "nfin_MAIN", str(best['nfin_MAIN']))
            set_var(ws, "nfin_MAIN_BTM", str(best['nfin_MAIN_BTM']))
            set_var(ws, "nfin_REP", str(best['nfin_REP']))
            set_var(ws, "nfin_REP_BTM", str(best['nfin_REP_BTM']))
            E(ws, "asiGenerateNetlist(asiGetCurrentSession())")

    print(f"{'='*80}")

    OUT_JSON.write_text(json.dumps({
        "num_evaluated": len(results),
        "num_contained": len(passing_final),
        "best": best,
        "top_results": all_sorted[:20],
    }, indent=2, default=str), encoding="utf-8")
    print(f"\nSaved to {OUT_JSON}")


if __name__ == "__main__":
    main()
