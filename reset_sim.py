"""
Reset simulator with asiQuitSimulator, then re-run to fix propagation.
Also try asiInterruptSim and asiSendSim.
"""
from __future__ import annotations
import time
from skillbridge import Workspace


def E(ws, expr: str):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"__error__": str(ex)}


def is_ok(v):
    return v is not None and not isinstance(v, dict) and v != "nil"


def set_var(ws, name, value):
    E(ws, f'asiSetDesignVarVal(asiGetCurrentSession() "{name}" "{value}")')


def get_var(ws, name):
    return E(ws, f'asiGetDesignVarVal(asiGetCurrentSession() "{name}")')


PAD = "TX_0_OUT_PAD"
REP = "TX_0_OUT_REP"
T = 3.0e-9


def probe_both(ws, label=""):
    p = E(ws, f'value(v("{PAD}" ?result "tran") {T:.6e})')
    r = E(ws, f'value(v("{REP}" ?result "tran") {T:.6e})')
    print(f"  [{label}] PAD={p}  REP={r}")


def wait_for_result(ws, timeout=60):
    for i in range(timeout * 2):
        p = E(ws, f'value(v("{PAD}" ?result "tran") {T:.6e})')
        if is_ok(p):
            try:
                float(str(p))
                return True
            except:
                pass
        time.sleep(0.5)
    return False


def main():
    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()

    print("="*80)
    print("RESET SIMULATOR")
    print("="*80)

    # Step 1: Read current results (stale)
    print("\n1. Current stale results:")
    probe_both(ws, "stale")

    # Step 2: Set variables to extreme
    print("\n2. Setting nfin_REP=2, nfin_REP_BTM=2, nfin_MAIN=2, nfin_MAIN_BTM=2")
    set_var(ws, "nfin_MAIN", "2")
    set_var(ws, "nfin_MAIN_BTM", "2")
    set_var(ws, "nfin_REP", "2")
    set_var(ws, "nfin_REP_BTM", "2")

    # Step 3: Try asiInterruptSim
    print("\n3. asiInterruptSim...")
    r = E(ws, 'asiInterruptSim(asiGetCurrentSession())')
    print(f"  => {r}")

    # Step 4: Try asiQuitSimulator  
    print("\n4. asiQuitSimulator...")
    r = E(ws, 'asiQuitSimulator(asiGetCurrentSession())')
    print(f"  => {r}")
    time.sleep(3)

    # Step 5: Generate netlist
    print("\n5. asiGenerateNetlist...")
    r = E(ws, 'asiGenerateNetlist(asiGetCurrentSession())')
    print(f"  => {r}")

    # Step 6: Try asiSendSim (this should start a fresh sim process)
    print("\n6. asiSendSim...")
    r = E(ws, 'asiSendSim(asiGetCurrentSession())')
    print(f"  => {r}")
    
    # Wait for result
    print("  Waiting for sim to complete...")
    ok = wait_for_result(ws, 60)
    if ok:
        probe_both(ws, "after asiSendSim")
    else:
        print("  TIMEOUT - trying asiRunSimulation next")

    # Step 7: Try regular asiRunSimulation after quit
    print("\n7. asiRunSimulation after quit...")
    ws["asiRunSimulation"](sess)
    print("  Waiting for sim...")
    ok = wait_for_result(ws, 60)
    if ok:
        probe_both(ws, "after asiRunSimulation post-quit")
    else:
        print("  TIMEOUT")

    # Step 8: Change variable and try again
    print("\n8. Change nfin_REP=20, nfin_REP_BTM=20 and run...")
    set_var(ws, "nfin_REP", "20")
    set_var(ws, "nfin_REP_BTM", "20")
    E(ws, 'asiGenerateNetlist(asiGetCurrentSession())')
    ws["asiRunSimulation"](sess)
    ok = wait_for_result(ws, 60)
    if ok:
        probe_both(ws, "nfin_REP=20")
    else:
        print("  TIMEOUT")

    # Compare
    print("\n9. Change back to nfin_REP=2 and run...")
    set_var(ws, "nfin_REP", "2")
    set_var(ws, "nfin_REP_BTM", "2")
    E(ws, 'asiGenerateNetlist(asiGetCurrentSession())')
    ws["asiRunSimulation"](sess)
    ok = wait_for_result(ws, 60)
    if ok:
        probe_both(ws, "nfin_REP=2")
    else:
        print("  TIMEOUT")

    # Restore
    set_var(ws, "nfin_MAIN", "2")
    set_var(ws, "nfin_MAIN_BTM", "2")
    set_var(ws, "nfin_REP", "13")
    set_var(ws, "nfin_REP_BTM", "7")
    print("\n[DONE]")


if __name__ == "__main__":
    main()
