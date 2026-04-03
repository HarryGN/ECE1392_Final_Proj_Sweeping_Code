"""
Phase 2: Combined sweep of nfin_MAIN, nfin_MAIN_BTM (PAD drive) +
nfin_REP, nfin_REP_BTM (REP drive) to achieve containment.

From Phase 1 we learned:
- PAD swing (0-0.7ns) with nfin_MAIN=2 is only ~0.10V pp
- REP swing is 0.35-0.60V pp regardless of nfin_REP/nfin_REP_BTM
- Channel NPORT0 attenuates PAD ~5x, so we need bigger PAD TX drive

Strategy:
1. First scan nfin_MAIN to find PAD swing >0.6V (enough to contain REP)
2. Then fine-tune nfin_REP/nfin_REP_BTM for best containment

Note: M_REP, M_REP_BTM, M_Main, M_Main_BTM design variables exist in ADE
but multi=1 is hardcoded in all netlist instances, so they have no effect.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np
from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
OUT_JSON = ROOT / "replica_combined_sweep_result.json"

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


def get_all_vars(ws) -> dict:
    raw = E(ws, "asiGetDesignVarList(asiGetCurrentSession())")
    out = {}
    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, (list, tuple)) and len(item) >= 2:
                out[str(item[0])] = str(item[1])
    return out


def configure_tran(ws, t_stop_s: float, errpreset: str):
    E(ws, f'asiChangeAnalysis(asiGetCurrentSession() ?name \'tran ?enable t ?stop "{t_stop_s:.6e}" ?errpreset \'{errpreset})')


def run_sim(ws, sess) -> bool:
    E(ws, "asiGenerateNetlist(asiGetCurrentSession())")
    ws["asiRunSimulation"](sess)
    for _ in range(60):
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

    all_vars = get_all_vars(ws)
    print(f"[INFO] Design variables ({len(all_vars)}):")
    for k, v in sorted(all_vars.items()):
        print(f"  {k} = {v}")

    # Save originals
    orig = {
        "nfin_MAIN": all_vars.get("nfin_MAIN", "2"),
        "nfin_MAIN_BTM": all_vars.get("nfin_MAIN_BTM", "2"),
        "nfin_REP": all_vars.get("nfin_REP", "6"),
        "nfin_REP_BTM": all_vars.get("nfin_REP_BTM", "2"),
    }
    print(f"\n[INFO] Originals: {orig}")

    # Configure analysis
    print(f"\n[CONFIG] Transient {T_STOP*1e9:.0f}ns, errpreset={ERRPRESET}")
    configure_tran(ws, T_STOP, ERRPRESET)

    times = np.linspace(T_WIN_LO, T_WIN_HI, N_SAMPLES)

    # ======================================================================
    # Phase 1: Sweep nfin_MAIN to find PAD swing levels
    # Keep nfin_REP and nfin_REP_BTM at typical middle values
    # ======================================================================
    print("\n" + "="*80)
    print("PHASE 1: Sweep nfin_MAIN/nfin_MAIN_BTM to map PAD swing")
    print("="*80)

    # Set REP to a middle value
    set_var(ws, "nfin_REP", "6")
    set_var(ws, "nfin_REP_BTM", "6")

    nfin_main_values = [2, 4, 6, 8, 10, 12, 16, 20]
    pad_map = {}  # nfin_MAIN -> PAD swing

    for nm in nfin_main_values:
        set_var(ws, "nfin_MAIN", str(nm))
        set_var(ws, "nfin_MAIN_BTM", str(nm))
        ok = run_sim(ws, sess)
        if not ok:
            print(f"  nfin_MAIN={nm:2d} => FAILED")
            continue

        pad = measure_swing(ws, PAD_NODE, times)
        rep = measure_swing(ws, REP_NODE, times)
        pad_map[nm] = pad

        contained = (rep['low'] is not None and pad['low'] is not None
                     and rep['low'] >= pad['low'] and rep['high'] <= pad['high'])
        flag = "OK" if contained else "MISS"

        print(f"  nfin_MAIN={nm:2d} => PAD=[{pad['low']:.4f},{pad['high']:.4f}] pp={pad['pp']:.4f}"
              f"  REP=[{rep['low']:.4f},{rep['high']:.4f}] pp={rep['pp']:.4f} [{flag}]")

    # ======================================================================
    # Phase 2: For nfin_MAIN values where PAD pp > REP pp could work,
    # do a refined nfin_REP/nfin_REP_BTM sweep
    # ======================================================================
    # Find nfin_MAIN values where PAD swing is large enough (pp > 0.35V)
    # since minimum REP pp is about 0.35V
    viable_main = [nm for nm, p in pad_map.items()
                   if p['pp'] is not None and p['pp'] > 0.35]

    if not viable_main:
        print("\n[WARNING] No nfin_MAIN gives PAD pp > 0.35V! Trying largest available.")
        viable_main = sorted(pad_map.keys(), key=lambda nm: pad_map[nm]['pp'] or 0, reverse=True)[:3]

    print(f"\n{'='*80}")
    print(f"PHASE 2: Fine sweep nfin_REP/nfin_REP_BTM for viable nfin_MAIN values: {viable_main}")
    print(f"{'='*80}")

    nfin_rep_values = [2, 4, 6, 8, 10, 12, 16, 20]
    nfin_rep_btm_values = [2, 4, 6, 8, 10, 12, 16, 20]

    results = []
    total = len(viable_main) * len(nfin_rep_values) * len(nfin_rep_btm_values)
    count = 0

    for nm in viable_main:
        set_var(ws, "nfin_MAIN", str(nm))
        set_var(ws, "nfin_MAIN_BTM", str(nm))

        for nfin_rep in nfin_rep_values:
            for nfin_rep_btm in nfin_rep_btm_values:
                count += 1
                set_var(ws, "nfin_REP", str(nfin_rep))
                set_var(ws, "nfin_REP_BTM", str(nfin_rep_btm))

                ok = run_sim(ws, sess)
                if not ok:
                    print(f"  [{count}/{total}] MAIN={nm:2d} REP={nfin_rep:2d} BTM={nfin_rep_btm:2d} => FAILED")
                    continue

                pad = measure_swing(ws, PAD_NODE, times)
                rep = measure_swing(ws, REP_NODE, times)

                if pad['low'] is None or rep['low'] is None:
                    print(f"  [{count}/{total}] MAIN={nm:2d} REP={nfin_rep:2d} BTM={nfin_rep_btm:2d} => No data")
                    continue

                contained = rep['low'] >= pad['low'] and rep['high'] <= pad['high']
                margin_low = rep['low'] - pad['low']
                margin_high = pad['high'] - rep['high']

                rec = {
                    "nfin_MAIN": nm,
                    "nfin_MAIN_BTM": nm,
                    "nfin_REP": nfin_rep,
                    "nfin_REP_BTM": nfin_rep_btm,
                    "PAD": pad,
                    "REP": rep,
                    "contained": contained,
                    "margin_low": margin_low,
                    "margin_high": margin_high,
                }
                results.append(rec)

                flag = "OK" if contained else "MISS"
                print(f"  [{count}/{total}] MAIN={nm:2d} REP={nfin_rep:2d} BTM={nfin_rep_btm:2d}"
                      f" => PAD=[{pad['low']:.4f},{pad['high']:.4f}] REP=[{rep['low']:.4f},{rep['high']:.4f}]"
                      f" mLo={margin_low:+.4f} mHi={margin_high:+.4f} [{flag}]")

    # ======================================================================
    # Restore & Report
    # ======================================================================
    for k, v in orig.items():
        set_var(ws, k, v)
    E(ws, "asiGenerateNetlist(asiGetCurrentSession())")

    passing = [r for r in results if r.get("contained")]
    all_sorted = sorted(results, key=lambda r: (
        0 if r.get("contained") else 1,
        -min(r.get("margin_low", -999), r.get("margin_high", -999)) if r.get("contained")
        else abs(min(r.get("margin_low", 0), 0)) + abs(min(r.get("margin_high", 0), 0))
    ))

    best = all_sorted[0] if all_sorted else None

    print(f"\n{'='*80}")
    print(f"RESULTS: {len(results)} points, {len(passing)} contained")
    if best:
        flag = "CONTAINED" if best.get("contained") else "NOT CONTAINED"
        print(f"Best: nfin_MAIN={best['nfin_MAIN']}, nfin_REP={best['nfin_REP']}, nfin_REP_BTM={best['nfin_REP_BTM']}")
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
            print(f"  nfin_MAIN={best['nfin_MAIN']}, nfin_MAIN_BTM={best['nfin_MAIN_BTM']}")
            print(f"  nfin_REP={best['nfin_REP']}, nfin_REP_BTM={best['nfin_REP_BTM']}")

    print(f"{'='*80}")

    payload = {
        "config": {
            "T_STOP": T_STOP,
            "T_WIN": [T_WIN_LO, T_WIN_HI],
            "ERRPRESET": ERRPRESET,
        },
        "phase1_pad_scan": {str(k): v for k, v in pad_map.items()},
        "viable_main": viable_main,
        "num_evaluated": len(results),
        "num_contained": len(passing),
        "best": best,
        "all_results": all_sorted[:50],
    }
    OUT_JSON.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    print(f"\nSaved to {OUT_JSON}")


if __name__ == "__main__":
    main()
