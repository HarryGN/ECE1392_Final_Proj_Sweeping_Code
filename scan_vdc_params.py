"""
Quick scan: list vdc parameter of all vdc instances to find which has vos_var expression.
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

    # single-line SKILL expression to extract only vdc param from all vdc instances
    result = E(ws, 'let((res) setq(gCv dbOpenCellViewByType("harry_guan_ece1392_2026" "tb_SBD_top" "schematic" "schematic" "r")) res=list() foreach(inst gCv~>instances when(inst~>master~>cellName == "vdc" let((cdf dcv) cdf=cdfGetInstCDF(inst) dcv=if(cdf then cdf~>vdc~>value else "no_cdf") res=cons(list(inst~>name dcv) res))) ) res)')
    print("All vdc instances and their vdc param:")
    print(result)

    # Also check vsource instances
    result2 = E(ws, 'let((res) res=list() foreach(inst gCv~>instances when(inst~>master~>cellName == "vsource" let((cdf) cdf=cdfGetInstCDF(inst) res=cons(list(inst~>name if(cdf then list(cdf~>srcType~>value cdf~>vdc~>value) else "no_cdf")) res))) ) res)')
    print("\nAll vsource instances:")
    print(result2)

    # Also list all vpulse td params
    result3 = E(ws, 'let((res) res=list() foreach(inst gCv~>instances when(inst~>master~>cellName == "vpulse" let((cdf) cdf=cdfGetInstCDF(inst) when(cdf res=cons(list(inst~>name cdf~>td~>value cdf~>v2~>value cdf~>v1~>value) res)))) ) res)')
    print("\nAll vpulse instances (td, v2, v1):")
    print(result3)


if __name__ == "__main__":
    main()
