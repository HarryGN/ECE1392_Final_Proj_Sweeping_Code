"""
maeRunSimulation() works! Now find the new results and read them.
"""
from __future__ import annotations
import time
from skillbridge import Workspace


def E(ws, expr: str):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"__error__": str(ex)}


def main():
    ws = Workspace.open(5055)
    sess = 'asiGetCurrentSession()'
    base = "/nfs/ug/homes-0/g/guanhao7/simulation/harry_guan_ece1392_2026/tb_SBD_top/maestro/results/maestro"

    print("="*80)
    print("MAESTRO RUN + PROPER RESULT LOADING")
    print("="*80)

    # Check what ExplorerRun directories exist
    print("\n1. ExplorerRun directories:")
    r = E(ws, f'getDirFiles("{base}")')
    print(f"  {r}")

    # Check ExplorerRun.0 subdirs
    print("\n2. ExplorerRun.0 subdirs:")
    r = E(ws, f'getDirFiles("{base}/ExplorerRun.0")')
    print(f"  {r}")

    # Set nfin_REP=2 (small value)
    print("\n3. Set nfin_REP=2, nfin_REP_BTM=2:")
    E(ws, f'asiSetDesignVarVal({sess} "nfin_REP" "2")')
    E(ws, f'asiSetDesignVarVal({sess} "nfin_REP_BTM" "2")')
    E(ws, f'asiSetDesignVarVal({sess} "nfin_MAIN" "2")')
    E(ws, f'asiSetDesignVarVal({sess} "nfin_MAIN_BTM" "2")')
    
    # Run Maestro
    print("\n4. maeRunSimulation()...")
    r = E(ws, 'maeRunSimulation()')
    print(f"  => {r}")
    
    # Wait for simulation to complete
    print("  Waiting for simulation...")
    time.sleep(10)
    
    # Check ExplorerRun.0 subdirs again
    print("\n5. ExplorerRun.0 subdirs after run:")
    r = E(ws, f'getDirFiles("{base}/ExplorerRun.0")')
    print(f"  {r}")

    # Check for new run directories
    for i in range(5):
        d = f"{base}/ExplorerRun.{i}"
        exists = E(ws, f'isDir("{d}")')
        if exists == True:
            subs = E(ws, f'getDirFiles("{d}")')
            print(f"  ExplorerRun.{i}: {subs}")
    
    # Try to open latest results
    print("\n6. Open latest results:")
    # Check run 2, 3, etc.
    for run_id in ["1", "2", "3", "4", "5"]:
        rd = f"{base}/ExplorerRun.0/{run_id}"
        exists = E(ws, f'isDir("{rd}")')
        if exists == True:
            print(f"  Run {run_id} exists")
            contents = E(ws, f'getDirFiles("{rd}")')
            print(f"    contents: {contents}")
            
            # Try opening it
            test_rd = f"{rd}/harry_guan_ece1392_2026_tb_SBD_top_1"
            e2 = E(ws, f'isDir("{test_rd}")')
            if e2 == True:
                r = E(ws, f'openResults("{test_rd}")')
                print(f"    openResults => {r}")
                r = E(ws, 'selectResults(?result "tran")')
                print(f"    selectResults tran => {r}")
                if r and r != "nil" and r is not None:
                    p = E(ws, f'value(v("TX_0_OUT_PAD") 3e-9)')
                    rep = E(ws, f'value(v("TX_0_OUT_REP") 3e-9)')
                    print(f"    PAD={p}  REP={rep}")

    # Also check if maeRunSimulation returns quickly or blocks
    print("\n7. Check simulation status:")
    r = E(ws, 'asiGetSimStatus(asiGetCurrentSession())')
    print(f"  asiGetSimStatus => {r}")

    # Check if there's a way to get the run ID
    print("\n8. Get current run info:")
    r = E(ws, 'asiGetCurrentRun(asiGetCurrentSession())')
    print(f"  asiGetCurrentRun => {r}")

    # Read the old results with explicit path
    print("\n9. Read old run 1 results:")
    old_rd = f"{base}/ExplorerRun.0/1/harry_guan_ece1392_2026_tb_SBD_top_1"
    r = E(ws, f'openResults("{old_rd}")')
    print(f"  openResults => {r}")
    
    # List available results  
    r = E(ws, 'results()')
    print(f"  results() => {r}")
    
    # Try without ?result filter
    p = E(ws, f'value(v("TX_0_OUT_PAD") 3e-9)')
    rep = E(ws, f'value(v("TX_0_OUT_REP") 3e-9)')
    print(f"  PAD={p}  REP={rep}")

    # Restore
    E(ws, f'asiSetDesignVarVal({sess} "nfin_REP" "13")')
    E(ws, f'asiSetDesignVarVal({sess} "nfin_REP_BTM" "7")')

    print("\n[DONE]")


if __name__ == "__main__":
    main()
