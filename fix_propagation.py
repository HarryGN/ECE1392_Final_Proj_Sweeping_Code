"""
Fix propagation: try different sim invocation methods after Phase 2 kill.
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


def set_var(ws, name: str, value):
    E(ws, f'asiSetDesignVarVal(asiGetCurrentSession() "{name}" "{value}")')


def get_var(ws, name: str):
    return E(ws, f'asiGetDesignVarVal(asiGetCurrentSession() "{name}")')


PAD = "TX_0_OUT_PAD"
T = 3.0e-9


def probe(ws, label=""):
    """Probe the PAD final value"""
    v = E(ws, f'value(v("{PAD}" ?result "tran") {T:.6e})')
    print(f"  [{label}] PAD@3ns = {v}")
    return v


def main():
    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()

    print("="*80)
    print("FIXING PROPAGATION")
    print("="*80)

    # 1. Check current state
    print("\n1. Current state:")
    for v in ["nfin_MAIN", "nfin_MAIN_BTM", "nfin_REP", "nfin_REP_BTM"]:
        print(f"  {v} = {get_var(ws, v)}")
    probe(ws, "current")

    # 2. Try asiStopSimulation first (in case sim is stuck)
    print("\n2. Stopping any running sim...")
    r = E(ws, 'asiStopSimulation(asiGetCurrentSession())')
    print(f"  asiStopSimulation => {r}")

    # 3. Check simulator status
    print("\n3. Simulator status:")
    r = E(ws, 'asiGetSimStatus(asiGetCurrentSession())')
    print(f"  asiGetSimStatus => {r}")

    # 4. Try deleting results
    print("\n4. Delete results...")
    r = E(ws, 'asiDeleteResults(asiGetCurrentSession())')
    print(f"  asiDeleteResults => {r}")

    # 5. Set extreme values  
    print("\n5. Set extreme values (nfin_MAIN=2, nfin_REP=2)...")
    set_var(ws, "nfin_MAIN", "2")
    set_var(ws, "nfin_MAIN_BTM", "2")
    set_var(ws, "nfin_REP", "2")
    set_var(ws, "nfin_REP_BTM", "2")

    # 6. Try regenerate netlist
    print("\n6. Regenerate netlist...")
    r = E(ws, 'asiGenerateNetlist(asiGetCurrentSession())')
    print(f"  asiGenerateNetlist => {r}")

    # 7. Run with asiRunAll instead of asiRunSimulation
    print("\n7a. Trying asiRunSimulation...")
    ws["asiRunSimulation"](sess)
    time.sleep(20)
    probe(ws, "after asiRunSimulation")

    # 8. Check if value changed, if not try asiRunAll
    print("\n7b. Trying asiDeleteResults + asiRunAll...")
    E(ws, 'asiDeleteResults(asiGetCurrentSession())')
    E(ws, 'asiGenerateNetlist(asiGetCurrentSession())')
    time.sleep(2)

    # Try running simulation via different method
    r = E(ws, 'asiRunAll(asiGetCurrentSession())')
    print(f"  asiRunAll => {r}")
    time.sleep(20)
    probe(ws, "after asiRunAll")

    # 9. Try yet another method - direct spectre invocation check
    print("\n8. Check simulation directory...")
    r = E(ws, 'asiGetSimDir(asiGetCurrentSession())')
    print(f"  simDir => {r}")

    # 10. Try setting up a fresh tran analysis then run
    print("\n9. Reconfigure tran and run...")
    E(ws, 'asiDeleteResults(asiGetCurrentSession())')
    E(ws, f'asiChangeAnalysis(asiGetCurrentSession() ?name \'tran ?enable t ?stop "3e-9" ?errpreset \'moderate)')
    E(ws, 'asiGenerateNetlist(asiGetCurrentSession())')
    time.sleep(2)

    print("  Running simulation...")
    ws["asiRunSimulation"](sess)
    time.sleep(25)
    probe(ws, "after reconfigure+run")

    # 11. Now set different values and try again
    print("\n10. Change to nfin_REP=20, nfin_REP_BTM=20...")
    set_var(ws, "nfin_REP", "20")
    set_var(ws, "nfin_REP_BTM", "20")
    print(f"  Readback: nfin_REP={get_var(ws, 'nfin_REP')}, nfin_REP_BTM={get_var(ws, 'nfin_REP_BTM')}")

    E(ws, 'asiDeleteResults(asiGetCurrentSession())')
    E(ws, 'asiGenerateNetlist(asiGetCurrentSession())')
    ws["asiRunSimulation"](sess)
    time.sleep(25)
    probe(ws, "nfin_REP=20 nfin_REP_BTM=20")

    # Compare with REP=2,2
    print("\n11. Back to nfin_REP=2, nfin_REP_BTM=2...")
    set_var(ws, "nfin_REP", "2")
    set_var(ws, "nfin_REP_BTM", "2")
    E(ws, 'asiDeleteResults(asiGetCurrentSession())')
    E(ws, 'asiGenerateNetlist(asiGetCurrentSession())')
    ws["asiRunSimulation"](sess)
    time.sleep(25)
    probe(ws, "nfin_REP=2 nfin_REP_BTM=2")

    print("\n[DONE]")


if __name__ == "__main__":
    main()
