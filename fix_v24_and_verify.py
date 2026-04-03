"""
Fix V24.vdc from 'vos_var' to '0.4' using native skillbridge Python API.
Then verify by probing Vin_ILEQ0 and Vrep_ILEQ0 at t=0 for three vos values.
"""
from __future__ import annotations
import time
from skillbridge import Workspace


def E(ws, expr):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"__error__": str(ex)}


def probe_t0(ws, node):
    v = E(ws, f'value(v("{node}" ?result "tran") 0)')
    try:
        return float(str(v)) if v is not None and str(v) not in ('nil', 'None', '') else None
    except Exception:
        return None


def run_sim(ws, sess):
    E(ws, "asiGenerateNetlist(asiGetCurrentSession())")
    ws["asiRunSimulation"](sess)
    for _ in range(30):
        p = E(ws, 'value(v("D_Out" ?result "tran") 1n)')
        if p is not None and str(p) not in ('nil', 'None'):
            return True
        time.sleep(0.25)
    return False


def set_var(ws, name, value):
    return E(ws, f'asiSetDesignVarVal(asiGetCurrentSession() "{name}" "{value}")')


def main():
    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()

    # Open testbench schematic
    cv = ws.db.open_cell_view_by_type(
        "harry_guan_ece1392_2026", "tb_SBD_top", "schematic", "schematic", "a"  # 'a' = read-write
    )
    print(f"CellView (r/w): {cv}")

    # Find V24 instance
    v24 = None
    for inst in cv.instances:
        if inst.name == "V24":
            v24 = inst
            break
    if v24 is None:
        print("ERROR: V24 instance not found!")
        return

    cdf = ws.cdf.get_inst_c_d_f(v24)
    print(f"V24 CDF: {cdf}")
    print(f"V24 current vdc value: {cdf.vdc.value}")

    # Set V24.vdc = '0.4'
    print("\nSetting V24.vdc to '0.4' ...")
    cdf.vdc.value = "0.4"
    print(f"V24 vdc after set: {cdf.vdc.value}")

    # Save the schematic
    print("Saving schematic ...")
    ws.db.save(cv)
    print("Saved.")

    # Close and reopen to verify
    ws.db.close(cv)
    cv2 = ws.db.open_cell_view_by_type(
        "harry_guan_ece1392_2026", "tb_SBD_top", "schematic", "schematic", "r"
    )
    for inst in cv2.instances:
        if inst.name == "V24":
            cdf2 = ws.cdf.get_inst_c_d_f(inst)
            print(f"V24 vdc after save+reopen: {cdf2.vdc.value}")
            break

    # Regenerate netlist
    print("\nRegenerating netlist ...")
    E(ws, "asiGenerateNetlist(asiGetCurrentSession())")
    time.sleep(1)

    # Verify: sweep vos_var and check differential at t=0
    print("\n=== Verification: vos sweep after V24 fix ===")
    for vos in [-0.2, 0.0, 0.2]:
        set_var(ws, "vos_var", f"{vos:.4f}")
        run_sim(ws, sess)
        vrep = probe_t0(ws, "Vrep_ILEQ0")
        vin  = probe_t0(ws, "Vin_ILEQ0")
        diff = (vrep - vin) if (vrep is not None and vin is not None) else None
        print(f"  vos={vos:+.1f}V | Vrep@t=0={vrep:.4f}V  Vin@t=0={vin:.4f}V  diff={diff:.4f}V")
        if diff is not None and abs(diff - vos) < 0.05:
            print("    ✓ COUPLED correctly (diff ≈ vos)")
        elif diff is not None:
            print(f"    diff={diff:.4f}V (expected ~{vos:.2f}V)")


if __name__ == "__main__":
    main()
