"""
Use skillbridge NATIVE Python API (not evalstring) to inspect
voltage source instances in tb_SBD_top schematic.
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

    # Open CellView using native skillbridge call
    cv = ws.db.open_cell_view_by_type(
        "harry_guan_ece1392_2026", "tb_SBD_top", "schematic", "schematic", "r"
    )
    print(f"cv: {cv}")
    if cv is None:
        print("FAILED to open cv")
        return

    # Get instances list using Python proxy
    insts = cv.instances
    print(f"insts: {insts}")
    if insts is None:
        print("No instances returned")
        return

    # Iterate over instances
    print("\n=== All instances ===")
    for inst in insts:
        try:
            name = inst.name
            master = inst.master
            cell = master.cell_name if master else "?"
            lib = master.lib.name if master else "?"
            print(f"  {name}  lib={lib}  cell={cell}")
        except Exception as e:
            print(f"  ERROR: {e}")

    # Find V* instances and check dc param
    print("\n=== V* source parameters (dc, delay) ===")
    for inst in insts:
        try:
            name = inst.name
            if not name.startswith("V"):
                continue
            master = inst.master
            cell = master.cell_name if master else "?"
            # Try to get CDF
            cdf = ws.cdf.get_inst_c_d_f(inst)
            if cdf is None:
                print(f"  {name} ({cell}): no CDF")
                continue
            # Try common params
            dc_param = None
            delay_param = None
            try:
                dc_param = cdf.dc.value
            except Exception:
                pass
            try:
                delay_param = cdf.delay.value
            except Exception:
                pass
            # Also try v1
            v1_param = None
            try:
                v1_param = cdf.v1.value
            except Exception:
                pass
            print(f"  {name} ({cell}): dc={dc_param}  delay={delay_param}  v1={v1_param}")
        except Exception as e:
            print(f"  ERROR on {name}: {e}")


if __name__ == "__main__":
    main()
