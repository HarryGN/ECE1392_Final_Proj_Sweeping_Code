"""
Inspect all V* instances (voltage sources) in tb_SBD_top schematic
to find Vrep/Vin bias sources and read their dc/delay parameters.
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

    # Restore global cellview (already set in previous session)
    r = E(ws, 'setq(gCv dbOpenCellViewByType("harry_guan_ece1392_2026" "tb_SBD_top" "schematic" "schematic" "r"))')
    print(f"CellView: {'OK' if r else 'FAILED'}")

    # Get cell names (cellName attribute on master)
    print("\n=== Instance name -> cellName ===")
    result = E(ws, '''
foreach(mapcar inst gCv~>instances
  list(inst~>name inst~>master~>cellName)
)
''')
    print(result)

    # For each V* instance: get dc, pulse params via cdfGetInstCDF
    print("\n=== V* instance CDF parameters ===")
    for vname in ['V5', 'V3', 'V2', 'V4', 'V0', 'V7', 'V16', 'V14', 'V15',
                  'V18', 'V19', 'V20', 'V21', 'V22', 'V23', 'V24']:
        # Try to get dc param directly from instance's CDF
        param_dc = E(ws, f'''
let((inst cdf dcv delay)
  inst = dbFindInstByName(gCv "{vname}")
  if(inst then
    cdf = cdfGetInstCDF(inst)
    if(cdf then
      dcv   = cdf~>dc~>value
      delay = cdf~>delay~>value
      list("{vname}" inst~>master~>cellName dcv delay)
    else
      list("{vname}" inst~>master~>cellName "no_CDF" nil)
    )
  else
    list("{vname}" "not_found" nil nil)
  )
)
''')
        print(f"  {vname}: {param_dc}")

    # Also try via instance property list
    print("\n=== V5 and V3 all properties ===")
    for vname in ['V5', 'V3', 'V0', 'V2']:
        props = E(ws, f'''
let((inst)
  inst = dbFindInstByName(gCv "{vname}")
  if(inst then
    list(inst~>name inst~>master~>cellName 
         foreach(mapcar p inst~>prop list(p~>name p~>value)))
  else
    "NOT_FOUND"
  )
)
''')
        print(f"\n  props[{vname}]: {props}")


if __name__ == "__main__":
    main()
