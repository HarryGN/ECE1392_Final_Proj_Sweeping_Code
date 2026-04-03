"""
Two-track approach:
1. Test SKILL I/O: write a known string, read it back — determines if infile works at all
2. Open the schematic CellView directly (dbOpenCellViewByType) and list all instances,
   filtering for voltage sources, to find what drives Vrep_ILEQ.
"""
from __future__ import annotations
from pathlib import Path
from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
SIMBASE = "/nfs/ug/homes-0/g/guanhao7/simulation"
TEST_FILE = f"{SIMBASE}/isk_test_rw.txt"
NETDIR = f"{SIMBASE}/harry_guan_ece1392_2026/tb_SBD_top/maestro/results/maestro/ExplorerRun.0/1/harry_guan_ece1392_2026_tb_SBD_top_1/netlist"

def E(ws, expr):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"__error__": str(ex)}

def ok(v):
    return v is not None and not isinstance(v, dict) and v != "nil"

def flt(v):
    try:
        return float(str(v))
    except Exception:
        return None

def main():
    ws = Workspace.open(5055)

    # ================================================================
    # TEST 1: Write/read test to confirm SKILL I/O works
    # ================================================================
    print("=== TEST: SKILL file write/read round-trip ===")
    # Write using outfile + fprintf
    E(ws, f'setq(iskTestFile "{TEST_FILE}")')
    write_expr = """
    let((p)
        p = outfile(iskTestFile)
        if(p then
            fprintf(p "LINE1: hello world\\n")
            fprintf(p "LINE2: vos_var test\\n")
            fprintf(p "LINE3: tau_var test\\n")
            close(p)
            "WRITE_OK"
        else
            "WRITE_FAILED"
        )
    )
    """
    wr = E(ws, write_expr)
    print(f"  Write result: {wr}")

    fl = E(ws, 'fileLength(iskTestFile)')
    print(f"  fileLength after write: {fl}")

    # Try to read it back
    read_expr = """
    let((p buf lines)
        p = infile(iskTestFile)
        if(p then
            buf = readline(p)
            while(buf != nil
                lines = cons(buf lines)
                buf = readline(p)
            )
            close(p)
            reverse(lines)
        else
            list("READ_FAILED")
        )
    )
    """
    r = E(ws, read_expr)
    print(f"  Read result: {r}")

    if ok(r) and isinstance(r, list) and r[0] != "READ_FAILED":
        print("  [SKILL I/O WORKS]")
    else:
        print("  [SKILL I/O BROKEN — using Python-side alternative]")

    # ================================================================
    # TEST 2: Open schematic CellView via dbOpenCellViewByType
    # and list all instances → find sources driving Vrep_ILEQ
    # ================================================================
    print("\n=== Schematic CellView instance scan ===")

    # First, detect the library name
    lib_names = ["harry_guan_ece1392_2026"]
    cell_names = ["tb_SBD_top", "tb_SBD_TOP", "TB_SBD_TOP"]

    cv_ref = None
    for lib in lib_names:
        for cell in cell_names:
            cv = E(ws, f'dbOpenCellViewByType("{lib}" "{cell}" "schematic" "schematic" "r")')
            if ok(cv) and "cellView" in str(cv).lower():
                print(f"  Opened: {lib}/{cell}")
                cv_ref = cv
                break
        if cv_ref:
            break

    if cv_ref is None:
        print("  Could not open CellView directly. Trying via ADE session...")
        # Use the ADE session to get the current open design
        cv2 = E(ws, "hiGetCurrentWindow()~>cellView")
        print(f"  From window: {cv2}")
        cv_ref = cv2

    # Try to enumerate instances
    print("\n  Instances in design:")
    insts = E(ws, "cv~>instances" if cv_ref is None else
              f'let((cv) cv={cv_ref} cv~>instances)')

    # Use a direct SKILL let block to get instance info
    inst_scan = E(ws, """
    let((cv insts result instName cellName libName params)
        cv = hiGetCurrentWindow()~>cellView
        if(cv then
            insts = cv~>instances
            result = list()
            foreach(inst insts
                instName = inst~>name
                cellName = inst~>cellName
                libName  = inst~>libName
                result = cons(list(instName cellName libName) result)
            )
            reverse(result)
        else
            list("NO_CELLVIEW")
        )
    )
    """)

    if ok(inst_scan) and isinstance(inst_scan, list):
        print(f"  Found {len(inst_scan)} instances:")
        for item in inst_scan:
            if isinstance(item, (list, tuple)) and len(item) >= 3:
                iname, icell, ilib = str(item[0]), str(item[1]), str(item[2])
                flag = " <-- SOURCE?" if any(k in icell.lower() for k in
                       ["vsource","vdc","vpwl","vpulse","vsin","isource"]) else ""
                flag2 = " <-- RESISTOR?" if any(k in icell.lower() for k in ["res","r0","r1"]) else ""
                print(f"    [{iname}] cell={icell} lib={ilib}{flag}{flag2}")
    else:
        print(f"  inst_scan result: {str(inst_scan)[:200]}")

    # ================================================================
    # TEST 3: Read CDF parameters of specific instances
    # ================================================================
    print("\n=== CDF Parameter scan for bias sources ===")

    # Get specific instance parameters for sources
    cdf_scan = E(ws, """
    let((cv insts result instName cellName cdfData params)
        cv = hiGetCurrentWindow()~>cellView
        if(cv then
            insts = cv~>instances
            result = list()
            foreach(inst insts
                cellName = inst~>cellName
                if(rexMatchp("vsource.*\\|vdc.*\\|vpulse.*", cellName) || 
                   member(cellName list("vsource" "vdc" "vpulse" "vpwlf" "vsin" "idc" "isource")) then
                    instName = inst~>name
                    ; Try to read instance parameters
                    cdfData = cdfGetInstCDF(inst)
                    if(cdfData then
                        params = mapcar(lambda((p) list(p~>name p~>value)) cdfData~>parameters)
                        result = cons(list(instName cellName params) result)
                    else
                        result = cons(list(instName cellName "NO_CDF") result)
                    )
                )
            )
            reverse(result)
        else
            list("NO_CV")
        )
    )
    """)

    if ok(cdf_scan) and isinstance(cdf_scan, list):
        print(f"  Source instances found: {len(cdf_scan)}")
        for item in cdf_scan:
            if isinstance(item, (list, tuple)):
                iname = str(item[0])
                icell = str(item[1]) if len(item) > 1 else "?"
                params = item[2] if len(item) > 2 else []
                print(f"\n  [{iname}] cell={icell}")
                if isinstance(params, list):
                    for p in params:
                        if isinstance(p, (list, tuple)) and len(p) >= 2:
                            pname, pval = str(p[0]), str(p[1])
                            hi = any(k in str(pval).lower() for k in ["vos_var","tau_var","tau","vrep","vin"])
                            print(f"    {'>>>' if hi else '   '} {pname} = {pval}")
    else:
        print(f"  CDF scan result: {str(cdf_scan)[:300]}")

if __name__ == "__main__":
    main()
