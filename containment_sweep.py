"""
Full sweep to find nfin values where REP swing is contained within PAD swing
in the 0-0.7ns window.

Approach: Use maeRunSimulation() which we confirmed works,
and read results with selectResult("tran") + ymin/ymax/clip.

Goal: REP_min >= PAD_min AND REP_max <= PAD_max in 0-0.7ns window.
"""
from __future__ import annotations
import json
import time
from skillbridge import Workspace


def E(ws, expr: str):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"__error__": str(ex)}


PAD = "TX_0_OUT_PAD"
REP = "TX_0_OUT_REP"
T_START = 0.0
T_END = 0.7e-9
RUN_DIR = "/nfs/ug/homes-0/g/guanhao7/simulation/harry_guan_ece1392_2026/tb_SBD_top/maestro/results/maestro/ExplorerRun.0/1/harry_guan_ece1392_2026_tb_SBD_top_1"


def set_var(ws, name, value):
    E(ws, f'asiSetDesignVarVal(asiGetCurrentSession() "{name}" "{value}")')


def run_and_read(ws, var_dict, label=""):
    """Set vars, run sim, read 0-0.7ns window swing."""
    for k, v in var_dict.items():
        set_var(ws, k, str(v))
    
    # Run
    E(ws, 'maeRunSimulation()')
    time.sleep(12)
    
    # Open results
    E(ws, f'openResults("{RUN_DIR}")')
    E(ws, 'selectResult("tran")')
    
    # Read window swing
    p_max = E(ws, f'ymax(clip(v("{PAD}") {T_START:.6e} {T_END:.6e}))')
    p_min = E(ws, f'ymin(clip(v("{PAD}") {T_START:.6e} {T_END:.6e}))')
    r_max = E(ws, f'ymax(clip(v("{REP}") {T_START:.6e} {T_END:.6e}))')
    r_min = E(ws, f'ymin(clip(v("{REP}") {T_START:.6e} {T_END:.6e}))')
    
    try:
        result = {
            "pad_min": float(p_min), "pad_max": float(p_max),
            "pad_pp": float(p_max) - float(p_min),
            "rep_min": float(r_min), "rep_max": float(r_max),
            "rep_pp": float(r_max) - float(r_min),
        }
        result["margin_low"] = result["rep_min"] - result["pad_min"]  # want >= 0
        result["margin_high"] = result["pad_max"] - result["rep_max"]  # want >= 0
        result["contained"] = result["margin_low"] >= 0 and result["margin_high"] >= 0
        
        status = "HIT" if result["contained"] else "MISS"
        print(f"  [{label}] {status} PAD=[{result['pad_min']:.4f},{result['pad_max']:.4f}] pp={result['pad_pp']:.4f} "
              f"REP=[{result['rep_min']:.4f},{result['rep_max']:.4f}] pp={result['rep_pp']:.4f} "
              f"mLow={result['margin_low']:.4f} mHigh={result['margin_high']:.4f}")
        return result
    except Exception as ex:
        print(f"  [{label}] ERROR: {ex} (p_min={p_min} p_max={p_max} r_min={r_min} r_max={r_max})")
        return None


def main():
    ws = Workspace.open(5055)
    
    print("="*80)
    print("CONTAINMENT SWEEP")
    print("="*80)
    
    all_results = []
    
    # Phase 1: Quick scan of nfin_MAIN to understand PAD swing range
    print("\n--- Phase 1: nfin_MAIN scan (nfin_REP=2, others=2) ---")
    nfin_main_vals = [2, 4, 6, 8, 10, 14, 20]
    for nm in nfin_main_vals:
        r = run_and_read(ws, {
            "nfin_MAIN": nm, "nfin_MAIN_BTM": nm,
            "nfin_REP": 2, "nfin_REP_BTM": 2,
        }, f"MAIN={nm}")
        if r:
            r["nfin_MAIN"] = nm
            r["nfin_MAIN_BTM"] = nm
            r["nfin_REP"] = 2
            r["nfin_REP_BTM"] = 2
            all_results.append(r)

    # Phase 2: For each nfin_MAIN, scan nfin_REP to find containment
    print("\n--- Phase 2: nfin_REP scan for each nfin_MAIN ---")
    nfin_rep_vals = [1, 2, 3, 4, 5, 6, 8, 10, 14, 20]
    
    for nm in nfin_main_vals:
        print(f"\n  nfin_MAIN={nm}:")
        for nr in nfin_rep_vals:
            r = run_and_read(ws, {
                "nfin_MAIN": nm, "nfin_MAIN_BTM": nm,
                "nfin_REP": nr, "nfin_REP_BTM": nr,
            }, f"M={nm},R={nr}")
            if r:
                r["nfin_MAIN"] = nm
                r["nfin_MAIN_BTM"] = nm
                r["nfin_REP"] = nr
                r["nfin_REP_BTM"] = nr
                all_results.append(r)
                
                if r["contained"]:
                    print(f"  >>> HIT FOUND! nfin_MAIN={nm}, nfin_REP={nr}")

    # Phase 3: Asymmetric scan (different TOP/BTM)
    print("\n--- Phase 3: Asymmetric nfin_REP/nfin_REP_BTM ---")
    # Try large MAIN with small REP top, varying REP bottom
    for nm in [10, 14, 20]:
        for nr_top in [1, 2, 3]:
            for nr_btm in [1, 2, 3, 4, 6, 8, 10, 14, 20]:
                r = run_and_read(ws, {
                    "nfin_MAIN": nm, "nfin_MAIN_BTM": nm,
                    "nfin_REP": nr_top, "nfin_REP_BTM": nr_btm,
                }, f"M={nm},Rt={nr_top},Rb={nr_btm}")
                if r:
                    r["nfin_MAIN"] = nm
                    r["nfin_MAIN_BTM"] = nm
                    r["nfin_REP"] = nr_top
                    r["nfin_REP_BTM"] = nr_btm
                    all_results.append(r)
                    
                    if r["contained"]:
                        print(f"  >>> HIT! M={nm}, Rt={nr_top}, Rb={nr_btm}")

    # Save all results
    with open("containment_sweep_results.json", "w") as f:
        json.dump(all_results, f, indent=2)
    
    # Print summary
    print("\n" + "="*80)
    print("SUMMARY")
    print("="*80)
    
    hits = [r for r in all_results if r.get("contained")]
    if hits:
        print(f"\n{len(hits)} HIT(s) found:")
        for h in hits:
            print(f"  nfin_MAIN={h['nfin_MAIN']}, nfin_REP={h['nfin_REP']}, nfin_REP_BTM={h['nfin_REP_BTM']}")
            print(f"    PAD=[{h['pad_min']:.4f},{h['pad_max']:.4f}] REP=[{h['rep_min']:.4f},{h['rep_max']:.4f}]")
    else:
        print("\nNo containment found. Closest:")
        # Sort by sum of margin violations
        misses = sorted(all_results, key=lambda r: abs(min(0, r.get("margin_low", -999))) + abs(min(0, r.get("margin_high", -999))))
        for m in misses[:10]:
            print(f"  M={m.get('nfin_MAIN')}, Rt={m.get('nfin_REP')}, Rb={m.get('nfin_REP_BTM')}: "
                  f"mLow={m.get('margin_low',0):.4f} mHigh={m.get('margin_high',0):.4f}")
    
    # Restore defaults
    set_var(ws, "nfin_MAIN", "2")
    set_var(ws, "nfin_MAIN_BTM", "2")
    set_var(ws, "nfin_REP", "13")
    set_var(ws, "nfin_REP_BTM", "7")
    
    print("\n[DONE]")


if __name__ == "__main__":
    main()
