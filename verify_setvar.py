"""
Targeted diagnostic: verify asiSetDesignVarVal ACTUALLY changes what Spectre sees.
1. Read vos_var before/after set
2. Check if asiGenerateNetlist flushes the parameters line
3. Read Vrep_ILEQ at t=0 (DC OP) for each vos setting
"""
from __future__ import annotations
import time
from skillbridge import Workspace

NETDIR  = "/nfs/ug/homes-0/g/guanhao7/simulation/harry_guan_ece1392_2026/tb_SBD_top/maestro/results/maestro/ExplorerRun.0/1/harry_guan_ece1392_2026_tb_SBD_top_1/netlist"
NETFILE = f"{NETDIR}/netlist"


def E(ws, expr):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"__error__": str(ex)}


def get_var(ws, name):
    r = E(ws, f'asiGetDesignVarVal(asiGetCurrentSession() "{name}")')
    return r


def set_var(ws, name, value):
    return E(ws, f'asiSetDesignVarVal(asiGetCurrentSession() "{name}" "{value}")')


def probe(ws, node, t_s):
    v = E(ws, f'value(v("{node}" ?result "tran") {t_s:.6e})')
    try:
        return float(str(v)) if v is not None and str(v) not in ('nil', 'None') else None
    except Exception:
        return None


def main():
    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()

    # -------------------------------------------------------
    # STEP 1: Check current vos_var
    # -------------------------------------------------------
    v_before = get_var(ws, "vos_var")
    print(f"vos_var BEFORE: {v_before}")

    # -------------------------------------------------------
    # STEP 2: Try setting vos_var to -0.2 and read back
    # -------------------------------------------------------
    r = set_var(ws, "vos_var", "-0.2")
    print(f"set_var(-0.2) result: {r}")
    v_after = get_var(ws, "vos_var")
    print(f"vos_var AFTER set: {v_after}")

    # -------------------------------------------------------
    # STEP 3: Regenerate netlist and check file for parameters line
    # -------------------------------------------------------
    r_netlist = E(ws, "asiGenerateNetlist(asiGetCurrentSession())")
    print(f"asiGenerateNetlist result: {r_netlist}")
    time.sleep(1)

    # Grep netlist parameters line
    r_grep = E(ws, f'system("grep -n vos_var {NETFILE} > /tmp/vos_check.txt 2>&1")')
    print(f"grep system() rc: {r_grep}")
    time.sleep(0.5)

    # Check file size
    fl = E(ws, 'fileLength("/tmp/vos_check.txt")')
    print(f"grep output fileLength: {fl}")

    # Try to read using evalstring with simple while loop
    content = E(ws, 'let((fp ln res) fp=infile("/tmp/vos_check.txt") res="" while(ln=readline(fp) res=strcat(res ln "\\n")) when(fp close(fp)) res)')
    print(f"netlist grep for vos_var: {repr(content)}")

    # -------------------------------------------------------
    # STEP 4: Run simulation and read Vrep_ILEQ at t=0 AND t=130ps
    # -------------------------------------------------------
    print(f"\n--- Running sim with vos_var = -0.2 ---")
    ws["asiRunSimulation"](sess)
    for _ in range(30):
        p = E(ws, 'value(v("D_Out" ?result "tran") 1n)')
        if p is not None and str(p) not in ('nil', 'None'):
            break
        time.sleep(0.25)

    vrep_t0   = probe(ws, "Vrep_ILEQ0", 0)
    vrep_t130 = probe(ws, "Vrep_ILEQ0", 130e-12)
    vin_t0    = probe(ws, "Vin_ILEQ0", 0)
    vin_t130  = probe(ws, "Vin_ILEQ0", 130e-12)
    print(f"  vos_var=-0.2: Vrep_ILEQ0@t=0={vrep_t0}  @t=130p={vrep_t130}")
    print(f"  vos_var=-0.2: Vin_ILEQ0 @t=0={vin_t0}   @t=130p={vin_t130}")

    # -------------------------------------------------------
    # STEP 5: Set vos_var = +0.2, re-run, compare
    # -------------------------------------------------------
    r2 = set_var(ws, "vos_var", "0.2")
    print(f"\nset_var(+0.2) result: {r2}")
    v_after2 = get_var(ws, "vos_var")
    print(f"vos_var AFTER set: {v_after2}")
    E(ws, "asiGenerateNetlist(asiGetCurrentSession())")
    time.sleep(0.5)

    print(f"\n--- Running sim with vos_var = +0.2 ---")
    ws["asiRunSimulation"](sess)
    for _ in range(30):
        p = E(ws, 'value(v("D_Out" ?result "tran") 1n)')
        if p is not None and str(p) not in ('nil', 'None'):
            break
        time.sleep(0.25)

    vrep2_t0   = probe(ws, "Vrep_ILEQ0", 0)
    vrep2_t130 = probe(ws, "Vrep_ILEQ0", 130e-12)
    vin2_t0    = probe(ws, "Vin_ILEQ0", 0)
    vin2_t130  = probe(ws, "Vin_ILEQ0", 130e-12)
    print(f"  vos_var=+0.2: Vrep_ILEQ0@t=0={vrep2_t0}  @t=130p={vrep2_t130}")
    print(f"  vos_var=+0.2: Vin_ILEQ0 @t=0={vin2_t0}   @t=130p={vin2_t130}")

    # -------------------------------------------------------
    # VERDICT
    # -------------------------------------------------------
    print("\n=== VERDICT ===")
    if vrep_t0 is not None and vrep2_t0 is not None:
        delta_t0 = vrep2_t0 - vrep_t0
        print(f"  Vrep_ILEQ0@t=0: {vrep_t0:.4f} → {vrep2_t0:.4f}  Δ={delta_t0:.4f}V (expected ~0.4V)")
        if abs(delta_t0) > 0.1:
            print("  >>> COUPLING CONFIRMED - vos_var changes DC operating point!")
        else:
            print("  >>> STILL FROZEN - asiSetDesignVarVal not propagating to Spectre")
    else:
        print(f"  Could not probe t=0. vrep_t0={vrep_t0}, vrep2_t0={vrep2_t0}")
        print("  Try checking Vrep node names - may be named differently in this netlist")

    # -------------------------------------------------------
    # RESTORE vos_var to 0
    # -------------------------------------------------------
    set_var(ws, "vos_var", "0")


if __name__ == "__main__":
    main()
