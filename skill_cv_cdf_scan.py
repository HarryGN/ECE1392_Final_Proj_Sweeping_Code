"""
Two combined tests:
1. Enumerate instances via geGetEditCellView (not hiGetCurrentWindow~>cellView)
2. Check initial condition (IC) assignments for Vrep_ILEQ node
   — the 1MΩ RC filter has 100µs time constant; IC must carry vos_var offset

KEY INSIGHT: Vrep_res=1MΩ × Vrep_cap=100fF = 100µs RC.
In a 2ns tran sim, the cap NEVER charges via the resistor.
The DC offset from vos_var can only appear if the SPECTRE ic (initial condition)
of the capacitor node is set to reflect the vos_var offset.
OR the source is directly (not via RC) driving Vrep_ILEQ.
"""
from __future__ import annotations
from pathlib import Path
from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
NETDIR = "/nfs/ug/homes-0/g/guanhao7/simulation/harry_guan_ece1392_2026/tb_SBD_top/maestro/results/maestro/ExplorerRun.0/1/harry_guan_ece1392_2026_tb_SBD_top_1/netlist"

def E(ws, expr):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"__error__": str(ex)}

def ok(v):
    return v is not None and not isinstance(v, dict) and v != "nil"

def main():
    ws = Workspace.open(5055)

    # 1. Get edit cellview properly
    print("=== geGetEditCellView instance scan ===")
    cv_info = E(ws, """
    let((cv)
        cv = geGetEditCellView(hiGetCurrentWindow())
        if(cv then
            list(cv~>libName cv~>cellName cv~>viewName)
        else
            list("NO_CV")
        )
    )
    """)
    print(f"  CellView info: {cv_info}")

    # 2. List instance names
    inst_names = E(ws, """
    let((cv)
        cv = geGetEditCellView(hiGetCurrentWindow())
        if(cv then
            cv~>instances~>name
        else
            list("FAIL")
        )
    )
    """)
    print(f"\n  Instance names: {inst_names}")

    # 3. Full instance list with cell names
    inst_cells = E(ws, """
    let((cv)
        cv = geGetEditCellView(hiGetCurrentWindow())
        if(cv then
            mapcar(lambda((i) list(i~>name i~>cellName)) cv~>instances)
        else
            list("FAIL")
        )
    )
    """)
    print(f"\n  Instance names+cells: {inst_cells}")

    # 4. For each source-like instance, read CDF parameters
    print("\n=== CDF parameter scan for vsource instances ===")
    source_params = E(ws, """
    let((cv result)
        cv = geGetEditCellView(hiGetCurrentWindow())
        result = list()
        if(cv then
            foreach(inst cv~>instances
                when(member(inst~>cellName
                    list("vsource" "vdc" "vpulse" "vpwlf" "vsin" "isource" "idc"
                         "cap" "res" "ind"))
                    let((cdf plist)
                        cdf = cdfGetInstCDF(inst)
                        plist = if(cdf then
                            mapcar(lambda((p)
                                list(p~>name
                                     (if(stringp(p~>value) p~>value
                                        else string(p~>value))))
                            ) cdfData~>parameters)
                        else
                            list()
                        )
                        result = cons(list(inst~>name inst~>cellName plist) result)
                    )
                )
            )
        )
        reverse(result)
    )
    """)
    if ok(source_params) and isinstance(source_params, list):
        for item in source_params:
            if isinstance(item, (list, tuple)):
                print(f"  [{item[0]}] cell={item[1]}")
                if len(item) > 2 and isinstance(item[2], list):
                    for p in item[2]:
                        print(f"    {p}")

    # 5. Correct CDF scan
    print("\n=== CDF parameter scan v2 (correct cdfData ref) ===")
    source_params2 = E(ws, """
    let((cv result)
        cv = geGetEditCellView(hiGetCurrentWindow())
        result = list()
        if(cv then
            foreach(inst cv~>instances
                let((cdf plist)
                    cdf = cdfGetInstCDF(inst)
                    when(cdf
                        plist = mapcar(lambda((p)
                            list(p~>name
                                 (if(stringp(p~>value) p~>value
                                    else string(p~>value)))
                            )
                        cdf~>parameters)
                        result = cons(
                            list(inst~>name inst~>cellName plist)
                            result)
                    )
                )
            )
        )
        reverse(result)
    )
    """)
    if ok(source_params2) and isinstance(source_params2, list):
        print(f"  Found {len(source_params2)} instances with CDF:")
        for item in source_params2:
            if not isinstance(item, (list, tuple)):
                continue
            iname = str(item[0])
            icell = str(item[1]) if len(item) > 1 else "?"
            params = item[2] if len(item) > 2 else []
            is_src = any(k in icell.lower() for k in
                        ["vsource","vdc","vpulse","vpwlf","vsin","isource","idc"])
            is_rc  = any(k in icell.lower() for k in ["cap","res","ind"])
            tag = " [SOURCE]" if is_src else (" [R/C/L]" if is_rc else "")
            # Only print sources and RC elements or if params mention vos_var/tau
            has_key = isinstance(params, list) and any(
                isinstance(p, (list,tuple)) and len(p)>=2 and
                any(k in str(p[1]) for k in ["vos_var","tau_var","tau","vrep","Vrep"])
                for p in params)
            if is_src or is_rc or has_key:
                print(f"\n  [{iname}]{tag} cell={icell}")
                if isinstance(params, list):
                    for p in params[:20]:
                        if isinstance(p, (list, tuple)) and len(p) >= 2:
                            pname, pval = str(p[0]), str(p[1])
                            hi = any(k in pval for k in ["vos_var","tau_var","tau","vrep","Vrep","vin","Vin"])
                            print(f"    {'>>>' if hi else '   '} {pname:15s} = {pval}")
    else:
        print(f"  source_params2: {str(source_params2)[:300]}")

    # 6. Read .ic file to see initial conditions
    print("\n=== Spectre IC file (.ic) ===")
    ic_path = f"{NETDIR}/spectre.ic"
    # Use system cat to a known temp path then check fileLength
    ic_out = f"{NETDIR}/isk_ic_dump.txt"
    ret = E(ws, f'system("cat {ic_path} > {ic_out} 2>&1")')
    fl = E(ws, f'fileLength("{ic_out}")')
    print(f"  cat .ic exit={ret}, fileLength={fl}")

    # 7. Read .designVariables file content (already cat'd in v5)
    dv_file = f"{NETDIR}/isk_dv_direct.txt"        # written by v5 script
    fl2 = E(ws, f'fileLength("{dv_file}")')
    print(f"\n  .designVariables fileLength: {fl2} bytes")

    # Try to use SKILL string building to output key content
    print("\n=== Check netlist IC initial conditions for Vrep heirarchy ===")
    ic_lines = E(ws, f"""
    let((cmd out)
        cmd = strcat("grep -n Vrep {NETDIR}/spectre.ic > {NETDIR}/isk_ic_vrep.txt 2>&1")
        system(cmd)
        fileLength("{NETDIR}/isk_ic_vrep.txt")
    )
    """)
    print(f"  IC grep Vrep fileLength: {ic_lines}")

if __name__ == "__main__":
    main()
