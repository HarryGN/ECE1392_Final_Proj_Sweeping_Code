"""
Check netlist regeneration: verify variable values actually appear in generated netlist.
"""
from __future__ import annotations
import time
from skillbridge import Workspace


def E(ws, expr: str):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"__error__": str(ex)}


def set_var(ws, name, value):
    E(ws, f'asiSetDesignVarVal(asiGetCurrentSession() "{name}" "{value}")')


def get_var(ws, name):
    return E(ws, f'asiGetDesignVarVal(asiGetCurrentSession() "{name}")')


def main():
    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()

    print("="*80)
    print("NETLIST CHECK")
    print("="*80)

    # Get results dir
    rdir = E(ws, 'openResults()')
    print(f"Results dir: {rdir}")

    # Get netlist directory
    ndir = E(ws, 'asiGetNLDir(asiGetCurrentSession())')
    print(f"NL dir: {ndir}")

    # Try to find netlist file
    ndir2 = E(ws, 'asiGetNetlistDir(asiGetCurrentSession())')
    print(f"Netlist dir: {ndir2}")

    # Check what functions are available for netlist
    funcs = E(ws, 'buildString(setof(x listFunctions("asi*") rexMatchp("Netlist\\|netlist" symbolToString(x))) " ")')
    print(f"Netlist funcs: {funcs}")

    # Just get all asi* functions
    all_fns = E(ws, 'buildString(sort(setof(x listFunctions("asi*") t) \'alphalessp) " ")')
    print(f"\nAll asi* functions:\n{all_fns}")

    # Set nfin_REP to extreme value
    print("\n--- Setting nfin_REP=2 ---")
    set_var(ws, "nfin_REP", "2")
    print(f"  Readback: {get_var(ws, 'nfin_REP')}")

    # Generate netlist and check return value
    print("\n--- Generating netlist ---")
    r = E(ws, 'asiGenerateNetlist(asiGetCurrentSession())')
    print(f"  asiGenerateNetlist => {r}")

    # Try to read the generated netlist to see if nfin_REP=2 appears
    # First find the netlist file
    r = E(ws, 'system(sprintf(nil "ls -la %s" openResults()))')
    print(f"  ls results: {r}")

    # Search for the netlist file
    r = E(ws, 'system("find /nfs/ug/homes-0/g/guanhao7/simulation/harry_guan_ece1392_2026/tb_SBD_top/maestro -name \\\"netlist\\\" -type d -mmin -5 2>/dev/null | head -5")')
    print(f"  recent netlist dirs: {r}")

    r = E(ws, 'system("find /nfs/ug/homes-0/g/guanhao7/simulation/harry_guan_ece1392_2026/tb_SBD_top/maestro -name \\\"*.scs\\\" -mmin -5 2>/dev/null | head -10")')
    print(f"  recent .scs files: {r}")

    # Run sim and check return
    print("\n--- Running simulation ---")
    r = ws["asiRunSimulation"](sess)
    print(f"  asiRunSimulation => {r}")

    # Poll for completion
    for i in range(60):
        v = E(ws, f'value(v("TX_0_OUT_REP" ?result "tran") 3e-9)')
        if isinstance(v, str) and v != "nil":
            try:
                fv = float(v)
                print(f"  [{i}] REP@3ns = {fv}")
                break
            except:
                pass
        time.sleep(0.5)

    # Now change and try again
    print("\n--- Setting nfin_REP=20 ---")
    set_var(ws, "nfin_REP", "20")
    print(f"  Readback: {get_var(ws, 'nfin_REP')}")

    r = E(ws, 'asiGenerateNetlist(asiGetCurrentSession())')
    print(f"  asiGenerateNetlist => {r}")

    r = ws["asiRunSimulation"](sess)
    print(f"  asiRunSimulation => {r}")

    for i in range(60):
        v = E(ws, f'value(v("TX_0_OUT_REP" ?result "tran") 3e-9)')
        if isinstance(v, str) and v != "nil":
            try:
                fv = float(v)
                print(f"  [{i}] REP@3ns = {fv}")
                break
            except:
                pass
        time.sleep(0.5)

    # Restore
    set_var(ws, "nfin_REP", "13")
    set_var(ws, "nfin_REP_BTM", "7")
    print("\n[DONE]")


if __name__ == "__main__":
    main()
