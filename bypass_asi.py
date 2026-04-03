"""
Try direct OCEAN/Spectre API bypassing ASI.
Also check if the results we're reading are from results DB vs live sim.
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

    print("="*80)
    print("DIRECT SPECTRE/OCEAN BYPASS")
    print("="*80)

    # Check what results files exist
    print("\n1. Check openResults and selectResults:")
    r = E(ws, 'openResults()')
    print(f"  openResults => {r}")
    
    # Check if there's a results database
    r2 = E(ws, 'selectResults(?result "tran")')
    print(f"  selectResults tran => {r2}")

    # Try to see the run directory contents
    print("\n2. Check netlist directory for timestamp:")
    nd = E(ws, 'asiGetNetlistDir(asiGetCurrentSession())')
    print(f"  netlistDir => {nd}")
    
    # Check netlist file timestamp
    if nd and nd != "nil":
        r = E(ws, f'system("ls -la {nd}/netlist 2>/dev/null | tail -5")')
        print(f"  netlist files => {r}")
        
    # Check if simulator process exists
    print("\n3. Check for running spectre processes:")
    r = E(ws, 'system("ps aux | grep spectre | grep -v grep | head -5")')
    print(f"  => {r}")

    # Try ocnRun
    print("\n4. Try ocnRun:")
    r = E(ws, 'ocnRun("tran")')
    print(f"  ocnRun => {r}")

    # Try sevRun / run
    print("\n5. Try simulator(\"run\"):")
    r = E(ws, 'simulator("run")')
    print(f"  => {r}")

    # Try a direct spectre call
    print("\n6. Try run():")
    r = E(ws, 'run()')
    print(f"  => {r}")

    # Check asiGetCurrentSession type
    print("\n7. Session info:")
    s = E(ws, 'asiGetCurrentSession()')
    print(f"  session => {s}")
    st = E(ws, 'asiGetSessionType(asiGetCurrentSession())')
    print(f"  type => {st}")

    # Check Maestro-specific functions  
    print("\n8. Maestro run functions:")
    r = E(ws, 'maeMaestroProcRunAll(asiGetCurrentSession())')
    print(f"  maeMaestroProcRunAll => {r}")
    
    r = E(ws, 'maestroRun(asiGetCurrentSession())')
    print(f"  maestroRun => {r}")

    r = E(ws, 'maeRunSimulation(asiGetCurrentSession())')
    print(f"  maeRunSimulation => {r}")

    # Try sevRunEngine
    print("\n9. sevRunEngine:")
    r = E(ws, 'sevRunEngine()')
    print(f"  sevRunEngine => {r}")
    
    # Try sevSession
    print("\n10. sevSession related:")
    r = E(ws, 'sevGetCurrentSession()')
    print(f"  sevGetCurrentSession => {r}")

    # Check if asiRunSimulation actually triggers spectre
    print("\n11. Before/after spectre process check:")
    E(ws, 'system("echo BEFORE; ps aux | grep spectre | grep -v grep | wc -l")')
    
    # Set extreme variable
    E(ws, 'asiSetDesignVarVal(asiGetCurrentSession() "nfin_REP" "50")')
    rb = E(ws, 'asiGetDesignVarVal(asiGetCurrentSession() "nfin_REP")')
    print(f"  nfin_REP set to 50, readback: {rb}")
    
    E(ws, 'asiGenerateNetlist(asiGetCurrentSession())')
    
    # Check if netlist actually changed
    if nd and nd != "nil":
        print(f"\n12. Netlist after var change:")
        r = E(ws, f'system("grep nfin {nd}/netlist 2>/dev/null | head -10")')
        print(f"  grep nfin in netlist => {r}")
        
        r = E(ws, f'system("ls -la {nd}/netlist 2>/dev/null")')
        print(f"  netlist timestamp => {r}")

    # Try asiRunSimulation and watch for spectre process
    print("\n13. Run simulation + watch:")
    ws["asiRunSimulation"](ws["asiGetCurrentSession"]())
    time.sleep(2)
    r = E(ws, 'system("ps aux | grep spectre | grep -v grep | wc -l")')
    print(f"  spectre processes after run: {r}")

    # Read result
    p = E(ws, f'value(v("TX_0_OUT_PAD" ?result "tran") 3e-9)')
    rep = E(ws, f'value(v("TX_0_OUT_REP" ?result "tran") 3e-9)')
    print(f"  PAD={p}  REP={rep}")

    # Restore
    E(ws, 'asiSetDesignVarVal(asiGetCurrentSession() "nfin_REP" "13")')
    E(ws, 'asiSetDesignVarVal(asiGetCurrentSession() "nfin_REP_BTM" "7")')

    print("\n[DONE]")


if __name__ == "__main__":
    main()
