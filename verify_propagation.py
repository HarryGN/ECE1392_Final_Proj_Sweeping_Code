"""
Now that we know selectResult("tran") works and v() returns waves,
verify that value() works and that running new simulations produces different results.
"""
from __future__ import annotations
import time
from skillbridge import Workspace


def E(ws, expr: str):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"__error__": str(ex)}


PAD = "TX_0_OUT_PAD"
REP = "TX_0_OUT_REP"
T = 3.0e-9


def read_values(ws, label=""):
    """Read PAD and REP values at T using correct waveform API calls."""
    # First select the tran result
    E(ws, 'selectResult("tran")')
    
    # Get waveform values
    p = E(ws, f'value(v("{PAD}") {T:.6e})')
    r = E(ws, f'value(v("{REP}") {T:.6e})')
    
    # Also try ymin/ymax for swing
    p_max = E(ws, f'ymax(v("{PAD}"))')
    p_min = E(ws, f'ymin(v("{PAD}"))')
    r_max = E(ws, f'ymax(v("{REP}"))')
    r_min = E(ws, f'ymin(v("{REP}"))')
    
    print(f"  [{label}] PAD@3ns={p:.6f}  REP@3ns={r:.6f}" if isinstance(p, float) and isinstance(r, float) else f"  [{label}] PAD={p}  REP={r}")
    
    try:
        print(f"  [{label}] PAD range=[{float(p_min):.4f}, {float(p_max):.4f}] pp={float(p_max)-float(p_min):.4f}")
        print(f"  [{label}] REP range=[{float(r_min):.4f}, {float(r_max):.4f}] pp={float(r_max)-float(r_min):.4f}")
    except:
        print(f"  [{label}] PAD range: min={p_min} max={p_max}")
        print(f"  [{label}] REP range: min={r_min} max={r_max}")


def read_window_swing(ws, label="", t_start=0.0, t_end=0.7e-9):
    """Read swing in a specific time window."""
    E(ws, 'selectResult("tran")')
    
    # Use clip to get window, then ymin/ymax
    p_max = E(ws, f'ymax(clip(v("{PAD}") {t_start:.6e} {t_end:.6e}))')
    p_min = E(ws, f'ymin(clip(v("{PAD}") {t_start:.6e} {t_end:.6e}))')
    r_max = E(ws, f'ymax(clip(v("{REP}") {t_start:.6e} {t_end:.6e}))')
    r_min = E(ws, f'ymin(clip(v("{REP}") {t_start:.6e} {t_end:.6e}))')
    
    try:
        pp = float(p_max) - float(p_min)
        rp = float(r_max) - float(r_min)
        print(f"  [{label}] Window {t_start*1e9:.1f}-{t_end*1e9:.1f}ns:")
        print(f"    PAD: [{float(p_min):.4f}, {float(p_max):.4f}] pp={pp:.4f}")
        print(f"    REP: [{float(r_min):.4f}, {float(r_max):.4f}] pp={rp:.4f}")
        return {
            "pad_min": float(p_min), "pad_max": float(p_max), "pad_pp": pp,
            "rep_min": float(r_min), "rep_max": float(r_max), "rep_pp": rp,
        }
    except:
        print(f"  [{label}] PAD: min={p_min} max={p_max}")
        print(f"  [{label}] REP: min={r_min} max={r_max}")
        return None


def set_and_run(ws, var_dict, label=""):
    """Set design variables and run simulation."""
    sess = 'asiGetCurrentSession()'
    for k, v in var_dict.items():
        E(ws, f'asiSetDesignVarVal({sess} "{k}" "{v}")')
    
    # Verify readback
    for k, v in var_dict.items():
        rb = E(ws, f'asiGetDesignVarVal({sess} "{k}")')
        if str(rb) != str(v):
            print(f"  WARNING: {k} readback={rb} expected={v}")
    
    # Run simulation via maeRunSimulation
    print(f"  [{label}] Running simulation...")
    r = E(ws, 'maeRunSimulation()')
    print(f"  [{label}] maeRunSimulation => {r}")
    
    # Wait and check for new results
    time.sleep(15)
    
    # Re-open results (in case new run created)
    base = "/nfs/ug/homes-0/g/guanhao7/simulation/harry_guan_ece1392_2026/tb_SBD_top/maestro/results/maestro"
    
    # Check for new run directories
    runs = E(ws, f'getDirFiles("{base}/ExplorerRun.0")')
    print(f"  [{label}] Runs: {runs}")
    
    # Find highest numbered run
    max_run = 1
    if isinstance(runs, list):
        for item in runs:
            s = str(item)
            if s.isdigit():
                max_run = max(max_run, int(s))
    
    rd = f"{base}/ExplorerRun.0/{max_run}/harry_guan_ece1392_2026_tb_SBD_top_1"
    print(f"  [{label}] Opening results from run {max_run}: {rd}")
    r = E(ws, f'openResults("{rd}")')
    print(f"  [{label}] openResults => {r}")
    
    return max_run


def main():
    ws = Workspace.open(5055)

    print("="*80)
    print("VERIFICATION: VARIABLE PROPAGATION + WAVEFORM READING")
    print("="*80)

    # Read current (stale) values
    print("\n--- Baseline: Read existing results ---")
    base = "/nfs/ug/homes-0/g/guanhao7/simulation/harry_guan_ece1392_2026/tb_SBD_top/maestro/results/maestro"
    rd = f"{base}/ExplorerRun.0/1/harry_guan_ece1392_2026_tb_SBD_top_1"
    E(ws, f'openResults("{rd}")')
    read_values(ws, "existing-run1")
    read_window_swing(ws, "existing-run1", 0.0, 0.7e-9)

    # Run 1: Small nfin_REP
    print("\n--- Test 1: nfin_REP=2, nfin_MAIN=2 ---")
    run1 = set_and_run(ws, {
        "nfin_MAIN": "2", "nfin_MAIN_BTM": "2",
        "nfin_REP": "2", "nfin_REP_BTM": "2",
    }, "test1")
    read_values(ws, "test1")
    s1 = read_window_swing(ws, "test1", 0.0, 0.7e-9)

    # Run 2: Large nfin_REP
    print("\n--- Test 2: nfin_REP=20, nfin_MAIN=2 ---")
    run2 = set_and_run(ws, {
        "nfin_MAIN": "2", "nfin_MAIN_BTM": "2",
        "nfin_REP": "20", "nfin_REP_BTM": "20",
    }, "test2")
    read_values(ws, "test2")
    s2 = read_window_swing(ws, "test2", 0.0, 0.7e-9)

    # Compare
    print("\n--- Comparison ---")
    if s1 and s2:
        changed = abs(s1["rep_pp"] - s2["rep_pp"]) > 0.001
        print(f"  REP pp changed: {changed} ({s1['rep_pp']:.4f} vs {s2['rep_pp']:.4f})")
        if changed:
            print("  SUCCESS: Variable propagation is working!")
        else:
            print("  FAILURE: Still getting same results!")
    else:
        print("  Could not compare - missing data")

    # Restore
    sess = 'asiGetCurrentSession()'
    E(ws, f'asiSetDesignVarVal({sess} "nfin_MAIN" "2")')
    E(ws, f'asiSetDesignVarVal({sess} "nfin_MAIN_BTM" "2")')
    E(ws, f'asiSetDesignVarVal({sess} "nfin_REP" "13")')
    E(ws, f'asiSetDesignVarVal({sess} "nfin_REP_BTM" "7")')

    print("\n[DONE]")


if __name__ == "__main__":
    main()
