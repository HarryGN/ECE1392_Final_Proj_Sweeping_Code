"""
Read ALL CDF parameters for each V* instance to find which one has vos_var expression.
"""
from __future__ import annotations
from skillbridge import Workspace


def E(ws, expr):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"__error__": str(ex)}


def main():
    ws = Workspace.open(5055)

    cv = ws.db.open_cell_view_by_type(
        "harry_guan_ece1392_2026", "tb_SBD_top", "schematic", "schematic", "r"
    )

    # Use SKILL to iterate and print all CDF params for V* instances
    # evalstring with single-line SKILL
    print("=== All CDF params for V* instances (single-line SKILL) ===")
    result = E(ws, 'let((res) res=list() foreach(inst gCv~>instances when(rexMatchp("^V" inst~>name) let((cdf) cdf=cdfGetInstCDF(inst) if(cdf then res=cons(list(inst~>name inst~>master~>cellName foreach(mapcar p cdf~>parameters list(p~>name p~>value))) res) else res=cons(list(inst~>name "no_cdf") res))))) res)')
    print(result)

    # Alternatively, use native skillbridge for each instance
    print("\n=== Native API: iterate all V* instances ===")
    insts = cv.instances
    for inst in insts:
        name = inst.name
        if not name.startswith("V"):
            continue
        master = inst.master
        cell = master.cell_name if master else "?"
        cdf = ws.cdf.get_inst_c_d_f(inst)
        if cdf is None:
            print(f"\n{name} ({cell}): no CDF")
            continue
        params = cdf.parameters
        if params is None:
            print(f"\n{name} ({cell}): CDF but no params")
            continue
        print(f"\n{name} ({cell}):")
        for p in params:
            pname = p.name
            pval = p.value
            print(f"  {pname} = {repr(pval)}")


if __name__ == "__main__":
    main()
