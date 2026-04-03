"""
Echo Cancellation Replica TX Optimization (nfin_REP vs nfin_REP_BTM)

Objective: Minimize peak-to-peak voltage on (Vb - Vd) during transient evaluation.
- Vb: summing node where local TX echo arrives
- Vd: summing node where Replica TX signal (TX_0_OUT_REP) arrives
- Goal: Minimize |Vb - Vd| to achieve echo cancellation

Design Variables:
- nfin_REP: # fins in Replica TX pull-up (typical range: 2-8)
- nfin_REP_BTM: # fins in Replica TX pull-down (typical range: 1-4)

Algorithm: Discrete grid search over all (nfin_REP, nfin_REP_BTM) combinations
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
OUT_JSON = ROOT / "echo_cancel_opt_result.json"
OUT_PNG  = ROOT / "echo_cancel_opt_surface.png"


def E(ws, expr: str):
    """Evaluate SKILL expression, return result or error dict."""
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"__error__": str(ex)}


def is_ok(v):
    """Check if result is valid (not None, not error dict)."""
    return v is not None and not isinstance(v, dict) and v != "nil"


def set_var(ws, name: str, value: str):
    """Set ADE design variable."""
    E(ws, f'asiSetDesignVarVal(asiGetCurrentSession() "{name}" "{value}")')


def run_tran(ws, sess, stop_time: str = "2n"):
    """Run transient analysis with current design variable values."""
    E(ws, "asiGenerateNetlist(asiGetCurrentSession())")
    ws["asiRunSimulation"](sess)
    
    # Poll for waveform DB ready
    for _ in range(30):
        probe = E(ws, 'value(v("Vb" ?result "tran") 1n)')
        if is_ok(probe):
            return True
        import time
        time.sleep(0.25)
    return False


def measure_vb_vd_diff(ws, t_eval_s: float = 1e-9) -> dict:
    """
    Measure Vb and Vd waveforms at eval time.
    Return: {
        'vb': voltage at Vb,
        'vd': voltage at Vd,
        'diff': Vb - Vd,
        'success': bool
    }
    """
    vb = E(ws, f'value(v("Vb" ?result "tran") {t_eval_s:.6e})')
    vd = E(ws, f'value(v("Vd" ?result "tran") {t_eval_s:.6e})')
    
    if is_ok(vb) and is_ok(vd):
        try:
            vb_val = float(str(vb))
            vd_val = float(str(vd))
            return {
                "vb": vb_val,
                "vd": vd_val,
                "diff": vb_val - vd_val,
                "success": True,
            }
        except Exception:
            pass
    
    return {
        "vb": None,
        "vd": None,
        "diff": None,
        "success": False,
    }


def main():
    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()

    # === Configuration ===
    t_eval = 1e-9  # Evaluation time (1ns typical for transient settling)
    nfin_rep_range = range(4, 21, 2)  # nfin_REP: 4, 6, 8, ..., 20 fins (coarse + fine sweep strategy)
    nfin_rep_btm_range = range(2, 11, 2)  # nfin_REP_BTM: 2, 4, 6, ..., 10 fins
    
    print("\n" + "="*80)
    print("Echo Cancellation Replica TX Optimization")
    print("="*80)
    print(f"Design Variables: nfin_REP in {{{min(nfin_rep_range)}, ..., {max(nfin_rep_range)}}}")
    print(f"                  nfin_REP_BTM in {{{min(nfin_rep_btm_range)}, ..., {max(nfin_rep_btm_range)}}}")
    print(f"Total sweeps: {len(list(nfin_rep_range)) * len(list(nfin_rep_btm_range))}")
    print(f"Eval time: {t_eval*1e9:.1f} ns")
    print("Objective: Minimize |Vb - Vd|")
    print("="*80)

    results = []
    best_diff = float('inf')
    best_combo = None

    # Grid sweep
    for nfin_rep in nfin_rep_range:
        for nfin_rep_btm in nfin_rep_btm_range:
            # Set design variables
            set_var(ws, "nfin_REP", str(nfin_rep))
            set_var(ws, "nfin_REP_BTM", str(nfin_rep_btm))
            
            # Run simulation
            print(f"  nfin_REP={nfin_rep}, nfin_REP_BTM={nfin_rep_btm}  ", end="", flush=True)
            if not run_tran(ws, sess):
                print("TIMEOUT")
                results.append({
                    "nfin_REP": nfin_rep,
                    "nfin_REP_BTM": nfin_rep_btm,
                    "success": False,
                })
                continue
            
            # Measure differential
            m = measure_vb_vd_diff(ws, t_eval)
            if m["success"]:
                abs_diff = abs(m["diff"])
                results.append({
                    "nfin_REP": nfin_rep,
                    "nfin_REP_BTM": nfin_rep_btm,
                    "Vb": m["vb"],
                    "Vd": m["vd"],
                    "diff": m["diff"],
                    "abs_diff": abs_diff,
                    "success": True,
                })
                print(f"Vb={m['vb']:+.4f}V, Vd={m['vd']:+.4f}V, |diff|={abs_diff:.4e}V")
                
                # Track best
                if abs_diff < best_diff:
                    best_diff = abs_diff
                    best_combo = (nfin_rep, nfin_rep_btm, m)
            else:
                print("FAIL")
                results.append({
                    "nfin_REP": nfin_rep,
                    "nfin_REP_BTM": nfin_rep_btm,
                    "success": False,
                })

    # === Results & Plotting ===
    print("\n" + "="*80)
    print("OPTIMIZATION RESULTS")
    print("="*80)
    
    ok_results = [r for r in results if r.get("success")]
    
    if ok_results:
        best_r = min(ok_results, key=lambda r: r.get("abs_diff", float('inf')))
        print(f"\n[BEST] OPTIMAL COMBINATION FOUND:")
        print(f"  nfin_REP = {best_r['nfin_REP']}")
        print(f"  nfin_REP_BTM = {best_r['nfin_REP_BTM']}")
        print(f"  Vb = {best_r['Vb']:+.6f}V")
        print(f"  Vd = {best_r['Vd']:+.6f}V")
        print(f"  Vb - Vd = {best_r['diff']:+.6e}V")
        print(f"  |Vb - Vd| = {best_r['abs_diff']:.6e}V")
        
        # Create surface plot
        nfin_rep_vals = sorted(set(r["nfin_REP"] for r in ok_results))
        nfin_rep_btm_vals = sorted(set(r["nfin_REP_BTM"] for r in ok_results))
        
        # Build matrix
        matrix = np.full((len(nfin_rep_btm_vals), len(nfin_rep_vals)), np.nan)
        for r in ok_results:
            i = nfin_rep_btm_vals.index(r["nfin_REP_BTM"])
            j = nfin_rep_vals.index(r["nfin_REP"])
            matrix[i, j] = r["abs_diff"]
        
        fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 5))
        
        # Contour plot
        X, Y = np.meshgrid(nfin_rep_vals, nfin_rep_btm_vals)
        cs = ax1.contourf(X, Y, matrix * 1e6, levels=20, cmap="viridis")
        ax1.plot(best_r["nfin_REP"], best_r["nfin_REP_BTM"], "r*", markersize=20, label="Optimal")
        ax1.set_xlabel("nfin_REP (fins)")
        ax1.set_ylabel("nfin_REP_BTM (fins)")
        ax1.set_title("Echo Cancellation Error: |Vb - Vd| (uV)")
        ax1.set_xticks(nfin_rep_vals)
        ax1.set_yticks(nfin_rep_btm_vals)
        ax1.legend()
        cbar1 = plt.colorbar(cs, ax=ax1)
        cbar1.set_label("|Vb - Vd| (μV)")
        
        # Bar plot of best 10 combinations
        sorted_results = sorted(ok_results, key=lambda r: r.get("abs_diff", float('inf')))[:10]
        labels = [f"nR={r['nfin_REP']}\nnRB={r['nfin_REP_BTM']}" for r in sorted_results]
        values = [r.get("abs_diff", 0) * 1e6 for r in sorted_results]
        colors = ["red" if r == best_r else "steelblue" for r in sorted_results]
        ax2.bar(range(len(sorted_results)), values, color=colors)
        ax2.set_xlabel("Design Point")
        ax2.set_ylabel("|Vb - Vd| (μV)")
        ax2.set_title("Top 10 Optimal Points")
        ax2.set_xticks(range(len(sorted_results)))
        ax2.set_xticklabels(labels, fontsize=8)
        ax2.grid(axis="y", alpha=0.3)
        
        plt.tight_layout()
        plt.savefig(OUT_PNG, dpi=150, bbox_inches="tight")
        print(f"\n  Plot saved to: {OUT_PNG}")
    
    # Save JSON
    summary = {
        "objective": "Minimize |Vb - Vd| at t=1ns",
        "design_space": {
            "nfin_REP": f"{min(nfin_rep_range)} to {max(nfin_rep_range)}",
            "nfin_REP_BTM": f"{min(nfin_rep_btm_range)} to {max(nfin_rep_btm_range)}",
            "total_points": len(results),
        },
        "optimal": best_r if best_r else None,
        "all_results": results,
    }
    
    with open(OUT_JSON, "w") as f:
        json.dump(summary, f, indent=2)
    
    print(f"  JSON saved to: {OUT_JSON}")
    print("\n" + "="*80)


if __name__ == "__main__":
    main()
