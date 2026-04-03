"""
Read Vrep/Vin source parameters from schematic using single SKILL expressions.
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

    # Store CellView as a SKILL global variable
    r = E(ws, 'setq(gCv dbOpenCellViewByType("harry_guan_ece1392_2026" "tb_SBD_top" "schematic" "schematic" "r"))')
    print(f"setq(gCv ...): {r}")

    # Get instance names
    names = E(ws, 'gCv~>instances~>name')
    print(f"\nInstance names: {names}")

    # Get instance master cell names
    cells = E(ws, 'gCv~>instances~>master~>cell')
    print(f"\nMaster cells: {cells}")

    # Get instance master lib names
    libs = E(ws, 'gCv~>instances~>master~>lib~>name')
    print(f"\nMaster libs: {libs}")

    # Find all vsource/vdc/vpulse instances and check their dc parameter
    print("\n=== Checking dc param on all instances ===")
    result = E(ws, '''
let((gCv_insts results)
  gCv_insts = gCv~>instances
  results = list()
  foreach(inst gCv_insts
    let((cell dcv del)
      cell = inst~>master~>cell
      dcv  = cdfgGetInstPropValue(inst "dc")
      del  = cdfgGetInstPropValue(inst "delay")
      when(dcv || del
        results = cons(list(
          "name" inst~>name
          "cell" cell
          "dc" dcv
          "delay" del
        ) results)
      )
    )
  )
  results
)
''')
    print(f"DC/Delay params: {result}")

    # More direct: iterate and print each instance that has vsource-like cell names
    print("\n=== All vsource instances (vsource/vdc/vpulse/vsin/VDC) ===")
    result2 = E(ws, '''
let((results)
  results = list()
  foreach(inst gCv~>instances
    let((cell)
      cell = lowerCase(inst~>master~>cell)
      when(rexMatchp("v" cell)
        let((props inst~>prop~>name)
          results = cons(list(inst~>name inst~>master~>cell inst~>prop~>name inst~>prop~>value) results)
        )
      )
    )
  )
  results
)
''')
    print(f"vsource instances: {result2}")

    # Simplest: just get every instance name and its "dc" CDF param
    print("\n=== Simple: all instances names, lib/cell ===")
    summary = E(ws, '''
foreach(mapcar inst gCv~>instances
  list(inst~>name inst~>master~>lib~>name inst~>master~>cell)
)
''')
    print(f"All instances: {summary}")


if __name__ == "__main__":
    main()
