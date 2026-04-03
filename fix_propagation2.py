"""
Fix stuck simulator by trying to reset the ADE/Maestro session.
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


PAD = "TX_0_OUT_PAD"
T = 3.0e-9


def probe_rep(ws, label=""):
    """Probe both PAD and REP final values"""
    p = E(ws, f'value(v("{PAD}" ?result "tran") {T:.6e})')
    r = E(ws, f'value(v("TX_0_OUT_REP" ?result "tran") {T:.6e})')
    print(f"  [{label}] PAD@3ns={p}  REP@3ns={r}")
    return p


def main():
    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()
    print(f"Session handle: {sess}")

    # Method 1: Try to find and kill stale sim processes
    print("\n=== Method 1: Check for stale processes ===")
    r = E(ws, 'system("ps -ef | grep spectre | grep -v grep" )')
    print(f"  spectre procs: {r}")

    # Method 2: Try maestro session reset
    print("\n=== Method 2: Try session manipulation ===")
    # Get the cellview info
    r = E(ws, 'list(asiGetCellName(asiGetCurrentSession()) asiGetLibName(asiGetCurrentSession()) asiGetViewName(asiGetCurrentSession()))')
    print(f"  Cell info: {r}")

    # Try to list all available SKILL asi functions
    print("\n=== Method 3: List available asi functions ===")
    r = E(ws, 'buildString(remove(nil setof(x listFunctions("asi*") rexMatchp("asiRun" pcreCompile("asiRun")) )) " ")')
    print(f"  asiRun* functions: {r}")

    r = E(ws, 'buildString(remove(nil setof(x listFunctions("asi*") rexMatchp("asiNetlist" pcreCompile("asiNetlist")) )) " ")')
    print(f"  asiNetlist* functions: {r}")

    r = E(ws, 'buildString(remove(nil setof(x listFunctions("asi*") rexMatchp("asiDelete" pcreCompile("asiDelete")) )) " ")')
    print(f"  asiDelete* functions: {r}")

    r = E(ws, 'buildString(remove(nil setof(x listFunctions("asi*") rexMatchp("asiStop" pcreCompile("asiStop")) )) " ")')
    print(f"  asiStop* functions: {r}")

    # Check what asiRunSimulation actually returns
    print("\n=== Method 4: Check asiRunSimulation return ===")
    r = ws["asiRunSimulation"](sess)
    print(f"  asiRunSimulation returned: {r} (type: {type(r)})")
    
    # Wait and check
    print("  Waiting 30s for sim...")
    time.sleep(30)
    probe_rep(ws, "after fresh run")

    # Method 5: Try ocean/ocnxl approach
    print("\n=== Method 5: Direct ocean commands ===")
    r = E(ws, 'openResults()')
    print(f"  openResults: {r}")

    # Try selectResult
    r = E(ws, 'selectResult(\'tran)')
    print(f"  selectResult tran: {r}")

    # Try getData
    r = E(ws, f'getData("TX_0_OUT_PAD" ?result "tran")')
    print(f"  getData PAD: {r}")

    print("\n[DONE]")


if __name__ == "__main__":
    main()
