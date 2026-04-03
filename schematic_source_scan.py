"""
Deep schematic instance scanner — finds all voltage source instances,
reads their CDF parameters, and specifically reports what drives Vrep_ILEQ.
Also reports the tau_var usage in step/pulse sources.
"""
from __future__ import annotations
import json, time
from pathlib import Path
from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")

def E(ws, expr):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"__error__": str(ex)}

def ok(v):
    return v is not None and not isinstance(v, dict) and v != "nil"

def main():
    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()

    print("=== Schematic Source Scanner ===\n")

    # 1. Get current cellview from ADE session
    cv_expr = 'asiGetCurrentWindow(hiGetCurrentWindow())'
    cv = E(ws, "geGetEditCellView(hiGetCurrentWindow())")
    print(f"CellView: {cv}")

    # 2. Try to get CellView from session directly
    cv2 = E(ws, "asiGetCellView(asiGetCurrentSession())")
    print(f"Session CellView: {cv2}")

    # 3. List all instances in the CellView
    print("\n--- Instance list (via schematic cellview) ---")
    insts = E(ws, "cv~>instances")
    if ok(insts) and isinstance(insts, list):
        print(f"Found {len(insts)} instances")
        for inst in insts:
            iname  = E(ws, f'car({inst})~>name')  if isinstance(inst, str) else None
            icell  = E(ws, f'car({inst})~>cellName')
            ilib   = E(ws, f'car({inst})~>libName')
            print(f"  {iname} [{ilib}/{icell}]")
    else:
        # Try alternate form
        insts2 = E(ws, """
            let((cv insts)
                cv = asiGetCellView(asiGetCurrentSession())
                insts = cv~>instances
                insts
            )
        """)
        if ok(insts2) and isinstance(insts2, list):
            print(f"Alt: found {len(insts2)} instances")
        else:
            print(f"Could not enumerate instances via schematic: {insts2}")

    # 4. Netlist approach: find the simulation run directory
    print("\n--- Netlist file search ---")
    # Cadence typically writes the netlist to the psf/run directory
    simdir = E(ws, "asiGetWorkingDir(asiGetCurrentSession())")
    print(f"Working dir: {simdir}")

    rundir = E(ws, "asiGetResultsDir(asiGetCurrentSession())")
    print(f"Results dir: {rundir}")

    # 5. Try to list all ADE component/source parameters
    print("\n--- ADE Component Parameters ---")
    # Try getting the value of specific Vrep bias source
    # In Cadence TB, sources are usually named V0, V1, Vrep_bias, etc.
    # Try reading ADE "modelParamAliasTable" or "outputs"
    outputs = E(ws, "asiGetOutputList(asiGetCurrentSession())")
    print(f"Outputs: {str(outputs)[:300]}")

    # 6. Alternative: force print netlist to console and capture
    print("\n--- Forcing netlist regeneration and reading file ---")
    # Get netlist file path
    nettype = E(ws, "asiGetNetlistType(asiGetCurrentSession())")
    print(f"Netlist type: {nettype}")
    
    netfile = E(ws, "asiGetNetlistFile(asiGetCurrentSession())")
    print(f"Netlist file: {netfile}")

    # 7. Try to get all component parameters from the schematic
    print("\n--- Probing known source/bias node patterns ---")
    # If the netlist file path is known, we can read it remotely
    # Meanwhile, try OCEAN-style value check of the bias voltage at t=0
    # We'll check what the Vrep_ILEQ voltage is at t=0 (DC operating point)
    for node_t in [("Vrep_ILEQ0", 0.0), ("Vin_ILEQ0", 0.0), 
                   ("Vrep_ILEQ0", 130e-12), ("Vin_ILEQ0", 130e-12)]:
        node, t = node_t
        v = E(ws, f'value(v("{node}" ?result "tran") {t:.3e})')
        tag = "t=0" if t == 0.0 else "t=130p"
        print(f"  {node}@{tag} = {v}")

    # 8. Try to read CDF of source instances by common names
    print("\n--- Scan for sources by common naming convention ---")
    for src_name in ["V0", "V1", "V2", "V3", "V4", "V5", "V6", "V7", "V8",
                     "Vin_src", "Vrep_src", "Vbias_rep", "Voffset",
                     "VINPUT", "VOFFSET", "Vrep_bias", "Vin_bias",
                     "I0", "I1", "I2"]:
        # Check if it has a DC value
        for param in ["dc", "DC", "mag", "v1", "v2", "td", "delay"]:
            expr = f'asiGetInstParamValue(asiGetCurrentSession() "{src_name}" "{param}")'
            v = E(ws, expr)
            if ok(v):
                print(f"  {src_name}.{param} = {v}")

    result = {"simdir": str(simdir), "rundir": str(rundir), "netfile": str(netfile)}
    out = ROOT / "schematic_source_scan.json"
    out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"\nDone. Results -> {out}")

if __name__ == "__main__":
    main()
