"""
Sweep nfin_REP and nfin_REP_BTM through design variables.
Transient 3ns, errpreset=moderate.
Goal: TX_0_OUT_REP swing fits inside TX_0_OUT_PAD swing (measured 0-0.7ns window).

Step 1: diagnostic — confirm variable propagation works.
Step 2: sweep nfin_REP, nfin_REP_BTM (and M via CDF if multi is hardcoded).
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np
from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
OUT_JSON = ROOT / "replica_nfin_sweep_result.json"

LIB = "harry_guan_ece1392_2026"
CELL = "tb_SBD_top"

T_STOP = 3.0e-9          # 3 ns transient
T_WIN_LO = 0.0           # measurement window start
T_WIN_HI = 0.7e-9        # measurement window end (0.7 ns)
N_SAMPLES = 71           # samples in the 0-0.7 ns window
ERRPRESET = "moderate"

# Nodes to measure
PAD_NODE = "TX_0_OUT_PAD"
REP_NODE = "TX_0_OUT_REP"

# Sweep ranges for nfin
NFIN_REP_VALUES     = [2, 4, 6, 8, 10, 12, 16, 20]
NFIN_REP_BTM_VALUES = [2, 4, 6, 8, 10, 12, 16, 20]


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
    """Configure transient analysis: 3ns, moderate errpreset."""
    E(ws, f'asiChangeAnalysis(asiGetCurrentSession() ?name \'tran ?enable t ?stop "{t_stop_s:.6e}" ?errpreset \'{errpreset})')


def run_sim(ws, sess) -> bool:
    """Regenerate netlist and run simulation. Wait for results."""
    E(ws, "asiGenerateNetlist(asiGetCurrentSession())")
    ws["asiRunSimulation"](sess)
    # Wait for results to become available
    for i in range(60):
        p = E(ws, f'value(v("{PAD_NODE}" ?result "tran") {T_STOP:.6e})')
        if is_ok(p):
            return True
        time.sleep(0.5)
    return False


def measure_swing(ws, node: str, times: np.ndarray) -> dict:
    """Sample a node at given times and return min/max/pp."""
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

    # ------------------------------------------------------------------
    # Step 0: Read current design variables
    # ------------------------------------------------------------------
    all_vars = get_all_vars(ws)
    print(f"[INFO] All ADE design variables ({len(all_vars)}):")
    for k, v in sorted(all_vars.items()):
        print(f"  {k} = {v}")

    # Save originals for restoration
    orig_nfin_REP = all_vars.get("nfin_REP", "6")
    orig_nfin_REP_BTM = all_vars.get("nfin_REP_BTM", "2")
    print(f"\n[INFO] Original: nfin_REP={orig_nfin_REP}, nfin_REP_BTM={orig_nfin_REP_BTM}")

    # ------------------------------------------------------------------
    # Step 1: Configure transient 3ns, moderate
    # ------------------------------------------------------------------
    print(f"\n[STEP 1] Configuring transient {T_STOP*1e9:.0f}ns, errpreset={ERRPRESET}")
    configure_tran(ws, T_STOP, ERRPRESET)

    # ------------------------------------------------------------------
    # Step 2: Diagnostic — run baseline, then change nfin_REP to extreme
    # ------------------------------------------------------------------
    print("\n[STEP 2] Diagnostic: baseline run with current values")
    times = np.linspace(T_WIN_LO, T_WIN_HI, N_SAMPLES)

    ok = run_sim(ws, sess)
    if not ok:
        print("[ERROR] Baseline simulation did not produce results!")
        return

    pad_base = measure_swing(ws, PAD_NODE, times)
    rep_base = measure_swing(ws, REP_NODE, times)
    print(f"  Baseline PAD swing (0-0.7ns): low={pad_base['low']:.6f} high={pad_base['high']:.6f} pp={pad_base['pp']:.6f}")
    print(f"  Baseline REP swing (0-0.7ns): low={rep_base['low']:.6f} high={rep_base['high']:.6f} pp={rep_base['pp']:.6f}")

    # Now set extreme values to test propagation
    print("\n[STEP 2b] Setting nfin_REP=20, nfin_REP_BTM=20 for propagation test")
    set_var(ws, "nfin_REP", "20")
    set_var(ws, "nfin_REP_BTM", "20")

    # Verify ADE reads them back
    v1 = get_var(ws, "nfin_REP")
    v2 = get_var(ws, "nfin_REP_BTM")
    print(f"  ADE readback: nfin_REP={v1}, nfin_REP_BTM={v2}")

    ok = run_sim(ws, sess)
    if not ok:
        print("[ERROR] Propagation test simulation did not produce results!")
        # Restore
        set_var(ws, "nfin_REP", orig_nfin_REP)
        set_var(ws, "nfin_REP_BTM", orig_nfin_REP_BTM)
        return

    rep_test = measure_swing(ws, REP_NODE, times)
    print(f"  Test REP swing (nfin=20/20): low={rep_test['low']:.6f} high={rep_test['high']:.6f} pp={rep_test['pp']:.6f}")

    propagation_ok = (rep_base['low'] != rep_test['low']) or (rep_base['high'] != rep_test['high'])
    print(f"  Propagation {'OK — values changed!' if propagation_ok else 'FAILED — values identical!'}")

    if not propagation_ok:
        print("\n[FALLBACK] Design variable propagation failed. Trying CDF-level patching...")
        # Restore design variables
        set_var(ws, "nfin_REP", orig_nfin_REP)
        set_var(ws, "nfin_REP_BTM", orig_nfin_REP_BTM)
        run_cdf_sweep(ws, sess, times, pad_base, orig_nfin_REP, orig_nfin_REP_BTM)
        return

    # ------------------------------------------------------------------
    # Step 3: Full sweep (design variable propagation works)
    # ------------------------------------------------------------------
    print(f"\n[STEP 3] Starting nfin sweep ({len(NFIN_REP_VALUES)}x{len(NFIN_REP_BTM_VALUES)} = {len(NFIN_REP_VALUES)*len(NFIN_REP_BTM_VALUES)} points)")
    results = []
    total = len(NFIN_REP_VALUES) * len(NFIN_REP_BTM_VALUES)
    count = 0

    for nfin_rep in NFIN_REP_VALUES:
        for nfin_rep_btm in NFIN_REP_BTM_VALUES:
            count += 1
            set_var(ws, "nfin_REP", str(nfin_rep))
            set_var(ws, "nfin_REP_BTM", str(nfin_rep_btm))

            ok = run_sim(ws, sess)
            if not ok:
                print(f"  [{count}/{total}] nfin_REP={nfin_rep:2d} nfin_REP_BTM={nfin_rep_btm:2d} => FAILED")
                continue

            pad = measure_swing(ws, PAD_NODE, times)
            rep = measure_swing(ws, REP_NODE, times)

            if pad['low'] is None or rep['low'] is None:
                print(f"  [{count}/{total}] nfin_REP={nfin_rep:2d} nfin_REP_BTM={nfin_rep_btm:2d} => No data")
                continue

            contained = rep['low'] >= pad['low'] and rep['high'] <= pad['high']
            margin_low = rep['low'] - pad['low']
            margin_high = pad['high'] - rep['high']

            rec = {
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
            print(f"  [{count}/{total}] nfin_REP={nfin_rep:2d} nfin_REP_BTM={nfin_rep_btm:2d}"
                  f" => PAD=[{pad['low']:.4f},{pad['high']:.4f}] REP=[{rep['low']:.4f},{rep['high']:.4f}]"
                  f" mLo={margin_low:+.4f} mHi={margin_high:+.4f} [{flag}]")

    # Restore original values
    set_var(ws, "nfin_REP", orig_nfin_REP)
    set_var(ws, "nfin_REP_BTM", orig_nfin_REP_BTM)
    E(ws, "asiGenerateNetlist(asiGetCurrentSession())")

    save_results(results, pad_base, rep_base)


def run_cdf_sweep(ws, sess, times, pad_base, orig_nfin_REP, orig_nfin_REP_BTM):
    """
    Fallback: patch M2/M3 CDF nfin values directly, then regenerate netlist and run.
    This bypasses the broken design variable propagation.
    """
    print("[CDF SWEEP] Opening schematic for CDF patching...")

    cv = ws.db.open_cell_view_by_type(LIB, CELL, "schematic", "schematic", "a")

    # Find M2 and M3 instances
    m2_inst = None
    m3_inst = None
    for inst in cv.instances:
        if inst.name == "M2":
            m2_inst = inst
        elif inst.name == "M3":
            m3_inst = inst

    if m2_inst is None or m3_inst is None:
        print(f"[ERROR] Could not find M2 ({m2_inst}) or M3 ({m3_inst}) in schematic!")
        ws.db.close(cv)
        return

    # Read current CDF for M2 and M3
    m2_cdf = ws.cdf.get_inst_c_d_f(m2_inst)
    m3_cdf = ws.cdf.get_inst_c_d_f(m3_inst)

    # Figure out the CDF parameter name for nfin
    # Try common names: nfin, nf, fingers
    m3_nfin_param = None
    m2_nfin_param = None
    m3_multi_param = None
    m2_multi_param = None

    for param_name in ["nfin", "nf", "fingers"]:
        try:
            p = getattr(m3_cdf, param_name, None)
            if p is not None:
                m3_nfin_param = param_name
                print(f"  M3.{param_name} = {p.value}")
                break
        except Exception:
            pass

    for param_name in ["nfin", "nf", "fingers"]:
        try:
            p = getattr(m2_cdf, param_name, None)
            if p is not None:
                m2_nfin_param = param_name
                print(f"  M2.{param_name} = {p.value}")
                break
        except Exception:
            pass

    for param_name in ["multi", "m", "multiplier"]:
        try:
            p = getattr(m3_cdf, param_name, None)
            if p is not None:
                m3_multi_param = param_name
                print(f"  M3.{param_name} = {p.value}")
                break
        except Exception:
            pass

    for param_name in ["multi", "m", "multiplier"]:
        try:
            p = getattr(m2_cdf, param_name, None)
            if p is not None:
                m2_multi_param = param_name
                print(f"  M2.{param_name} = {p.value}")
                break
        except Exception:
            pass

    if m3_nfin_param is None or m2_nfin_param is None:
        print("[ERROR] Could not find nfin CDF parameter on M2/M3!")
        ws.db.close(cv)
        return

    # Save original CDF values
    m3_orig_nfin = getattr(m3_cdf, m3_nfin_param).value
    m2_orig_nfin = getattr(m2_cdf, m2_nfin_param).value
    m3_orig_multi = getattr(m3_cdf, m3_multi_param).value if m3_multi_param else None
    m2_orig_multi = getattr(m2_cdf, m2_multi_param).value if m2_multi_param else None

    print(f"  M3 original: nfin={m3_orig_nfin}, multi={m3_orig_multi}")
    print(f"  M2 original: nfin={m2_orig_nfin}, multi={m2_orig_multi}")

    # --- Also patch M34 and M36 (TX_1 replica path, same variable binding)
    m34_inst = m36_inst = None
    for inst in cv.instances:
        if inst.name == "M34":
            m34_inst = inst
        elif inst.name == "M36":
            m36_inst = inst

    m34_cdf = ws.cdf.get_inst_c_d_f(m34_inst) if m34_inst else None
    m36_cdf = ws.cdf.get_inst_c_d_f(m36_inst) if m36_inst else None

    m34_orig_nfin = getattr(m34_cdf, m2_nfin_param).value if m34_cdf else None
    m36_orig_nfin = getattr(m36_cdf, m3_nfin_param).value if m36_cdf else None

    print(f"  M34 original nfin: {m34_orig_nfin}")
    print(f"  M36 original nfin: {m36_orig_nfin}")

    # Sweep
    results = []
    total = len(NFIN_REP_VALUES) * len(NFIN_REP_BTM_VALUES)
    count = 0

    try:
        for nfin_rep in NFIN_REP_VALUES:
            for nfin_rep_btm in NFIN_REP_BTM_VALUES:
                count += 1

                # Patch CDF: M3 and M36 get nfin_rep, M2 and M34 get nfin_rep_btm
                getattr(m3_cdf, m3_nfin_param).value = str(nfin_rep)
                getattr(m2_cdf, m2_nfin_param).value = str(nfin_rep_btm)
                if m36_cdf:
                    getattr(m36_cdf, m3_nfin_param).value = str(nfin_rep)
                if m34_cdf:
                    getattr(m34_cdf, m2_nfin_param).value = str(nfin_rep_btm)

                # Save schematic in memory (triggers netlist regen)
                ws.db.save(cv)

                ok = run_sim(ws, sess)
                if not ok:
                    print(f"  [{count}/{total}] nfin_REP={nfin_rep:2d} nfin_REP_BTM={nfin_rep_btm:2d} => FAILED (no results)")
                    continue

                pad = measure_swing(ws, PAD_NODE, times)
                rep = measure_swing(ws, REP_NODE, times)

                if pad['low'] is None or rep['low'] is None:
                    print(f"  [{count}/{total}] nfin_REP={nfin_rep:2d} nfin_REP_BTM={nfin_rep_btm:2d} => No data")
                    continue

                contained = rep['low'] >= pad['low'] and rep['high'] <= pad['high']
                margin_low = rep['low'] - pad['low']
                margin_high = pad['high'] - rep['high']

                rec = {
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
                print(f"  [{count}/{total}] nfin_REP={nfin_rep:2d} nfin_REP_BTM={nfin_rep_btm:2d}"
                      f" => PAD=[{pad['low']:.4f},{pad['high']:.4f}] REP=[{rep['low']:.4f},{rep['high']:.4f}]"
                      f" mLo={margin_low:+.4f} mHi={margin_high:+.4f} [{flag}]")

    finally:
        # ALWAYS restore original CDF values
        print("\n[RESTORE] Restoring original CDF values...")
        getattr(m3_cdf, m3_nfin_param).value = m3_orig_nfin
        getattr(m2_cdf, m2_nfin_param).value = m2_orig_nfin
        if m36_cdf:
            getattr(m36_cdf, m3_nfin_param).value = m36_orig_nfin
        if m34_cdf:
            getattr(m34_cdf, m2_nfin_param).value = m34_orig_nfin
        ws.db.save(cv)
        ws.db.close(cv)

        # Also restore design variables
        set_var(ws, "nfin_REP", orig_nfin_REP)
        set_var(ws, "nfin_REP_BTM", orig_nfin_REP_BTM)
        E(ws, "asiGenerateNetlist(asiGetCurrentSession())")
        print("[RESTORE] Done.")

    save_results(results, pad_base, {"low": None, "high": None, "pp": None})


def save_results(results, pad_base, rep_base):
    """Save results and find best point."""
    passing = [r for r in results if r.get("contained")]
    # Sort by: contained first, then minimum of (margin_low, margin_high) for best centering
    all_sorted = sorted(results, key=lambda r: (
        0 if r.get("contained") else 1,
        -min(r.get("margin_low", -999), r.get("margin_high", -999)) if r.get("contained")
        else abs(min(r.get("margin_low", 0), 0)) + abs(min(r.get("margin_high", 0), 0))
    ))

    best = all_sorted[0] if all_sorted else None

    print(f"\n{'='*80}")
    print(f"RESULTS: {len(results)} points evaluated, {len(passing)} contained")
    if best:
        flag = "CONTAINED" if best.get("contained") else "NOT CONTAINED"
        print(f"Best: nfin_REP={best['nfin_REP']}, nfin_REP_BTM={best['nfin_REP_BTM']}")
        print(f"  PAD=[{best['PAD']['low']:.4f}, {best['PAD']['high']:.4f}]")
        print(f"  REP=[{best['REP']['low']:.4f}, {best['REP']['high']:.4f}]")
        print(f"  margin_low={best['margin_low']:+.4f} margin_high={best['margin_high']:+.4f} [{flag}]")
    print(f"{'='*80}")

    payload = {
        "config": {
            "T_STOP": T_STOP,
            "T_WIN_LO": T_WIN_LO,
            "T_WIN_HI": T_WIN_HI,
            "ERRPRESET": ERRPRESET,
            "NFIN_REP_VALUES": NFIN_REP_VALUES,
            "NFIN_REP_BTM_VALUES": NFIN_REP_BTM_VALUES,
        },
        "baseline": {"PAD": pad_base, "REP": rep_base},
        "num_evaluated": len(results),
        "num_contained": len(passing),
        "best": best,
        "all_results": all_sorted,
    }
    OUT_JSON.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    print(f"\nResults saved to {OUT_JSON}")


if __name__ == "__main__":
    main()
