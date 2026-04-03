"""
Use the opened tb_SBD_top schematic CellView to inspect Vrep/Vin DC source components
and check if their dc parameter references vos_var.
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

    # Open tb_SBD_top schematic
    cv = E(ws, 'dbOpenCellViewByType("harry_guan_ece1392_2026" "tb_SBD_top" "schematic" "schematic" "r")')
    print(f"CellView: {cv}")
    if cv is None or (isinstance(cv, dict) and "__error__" in cv):
        print("FAILED to open CellView")
        return

    # List all instances
    print("\n=== All instance names and masters ===")
    inst_names = E(ws, 'foreach(mapcar inst cv~>instances string(inst~>name inst~>master~>cell))')
    print(f"inst name+cell: {inst_names}")

    # Get all instance cells
    cells = E(ws, 'foreach(mapcar inst cv~>instances inst~>master~>cell)')
    print(f"\nAll master cells: {cells}")

    # Find vsource/vdc instances
    print("\n=== vsource / vdc instances ===")
    vsrc_info = E(ws, '''
foreach(mapcar inst cv~>instances
  when((inst~>master~>cell == "vsource") || (inst~>master~>cell == "vdc") || (inst~>master~>cell == "vpulse") || (inst~>master~>cell == "vpwlf")
    list(inst~>name inst~>master~>cell 
         cdfgGetParamValue(inst "dc")
         cdfgGetParamValue(inst "dc0")
         cdfgGetParamValue(inst "v1")
         cdfgGetParamValue(inst "delay")
         cdfgGetParamValue(inst "td"))
  )
)
''')
    print(f"vsource instances: {vsrc_info}")

    # Also try: list all instances with their prop values
    print("\n=== All instances with property 'dc' ===")
    dc_props = E(ws, '''
let((result)
  result = list()
  foreach(inst cv~>instances
    let((dcval)
      dcval = cdfgGetInstProp(inst "dc")
      when(dcval
        result = cons(list(inst~>name dcval) result)
      )
    )
  )
  result
)
''')
    print(f"dc props: {dc_props}")

    # Try simpler approach - get all instance names first
    print("\n=== Simple instance names ===")
    names = E(ws, 'cv~>instances~>name')
    print(f"names: {names}")

    print("\n=== Simple instance cells ===")
    icells = E(ws, 'cv~>instances~>master~>cell')
    print(f"cells: {icells}")


if __name__ == "__main__":
    main()
