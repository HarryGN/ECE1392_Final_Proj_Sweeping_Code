"""
Read netlist files by first storing the path in a SKILL variable,
then using strcat to build the grep command.
"""
from __future__ import annotations
import json, time
from pathlib import Path
from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")

def E(ws, expr):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"__error__": str(ex)}

def ok(v):
    return v is not None and not isinstance(v, dict) and v != "nil"

def main():
    ws = Workspace.open(5055)

    NETDIR = "/nfs/ug/homes-0/g/guanhao7/simulation/harry_guan_ece1392_2026/tb_SBD_top/maestro/results/maestro/ExplorerRun.0/1/harry_guan_ece1392_2026_tb_SBD_top_1/netlist"

    # Step 1: store path in SKILL variable to avoid long string parsing
    r = E(ws, f'setq(iskNetDir "{NETDIR}")')
    print(f"Set iskNetDir: {r}")

    # Step 2: Run grep commands for each keyword, writing to separate temp files
    tmp1 = "/tmp/isk_vos.txt"
    tmp2 = "/tmp/isk_tau.txt"
    tmp3 = "/tmp/isk_vrep.txt"
    tmp4 = "/tmp/isk_all.txt"

    for keyword, tmpfile in [("vos_var", tmp1), ("tau_var", tmp2), ("Vrep_ILEQ", tmp3)]:
        cmd_expr = f'system(strcat("grep -rn {keyword} " iskNetDir " > {tmpfile} 2>&1"))'
        ret = E(ws, cmd_expr)
        print(f"grep {keyword}: ret={ret}")

    # Read each result file
    def read_tmp(ws, tmpfile):
        expr = f"""
        let((p line lines)
            p = infile("{tmpfile}")
            if(p then
                while((line = readline(p)) lines = cons(line lines))
                close(p)
                reverse(lines)
            else
                list("NOT_FOUND")
            )
        )
        """
        r = E(ws, expr)
        if ok(r) and isinstance(r, list):
            return [str(x) for x in r]
        return [f"ERROR: {r}"]

    print("\n=== vos_var hits ===")
    vos_lines = read_tmp(ws, tmp1)
    for l in vos_lines:
        print(f"  {l}")

    print("\n=== tau_var hits ===")
    tau_lines = read_tmp(ws, tmp2)
    for l in tau_lines:
        print(f"  {l}")

    print("\n=== Vrep_ILEQ hits ===")
    vrep_lines = read_tmp(ws, tmp3)
    for l in vrep_lines[:30]:  # limit output
        print(f"  {l}")

    # Also dump the .designVariables and .stimulusFile content
    for fname in [".stimulusFile", ".designVariables", ".tb_SBD_top.parameters",
                  "netlist", "input.scs"]:
        print(f"\n=== {fname} ===")
        # Use cat to tmp file then infile
        catfile = "/tmp/isk_catfile.txt"
        ret = E(ws, f'system(strcat("cat " iskNetDir "/{fname} > {catfile} 2>&1"))')
        lines = read_tmp(ws, catfile)
        if lines and lines[0] != "NOT_FOUND" and not lines[0].startswith("ERROR"):
            for i, l in enumerate(lines[:80]):
                kw_hi = any(k in l for k in ["vos_var", "tau_var", "Vrep", "bias", "vsource", "vdc", "vpulse"])
                tag = ">>>" if kw_hi else "   "
                print(f"{tag} {i+1:3d}: {l}")
        else:
            print(f"  (empty or not found: {lines[:2]})")

    # Also read the netlistObject slot
    print("\n=== Session netlistObject ===")
    no = E(ws, "asiGetCurrentSession()~>netlistObject")
    print(f"  {no}")
    
    no2 = E(ws, "asiGetCurrentSession()~>netlistObject~>netlistPath")
    print(f"  netlistPath: {no2}")

    no3 = E(ws, "asiGetCurrentSession()~>netlistObject~>simulationDirectory")
    print(f"  simDir: {no3}")

if __name__ == "__main__":
    main()
