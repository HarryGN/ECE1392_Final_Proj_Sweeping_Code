"""
Write output files into the simulation NFS path (which SKILL can access),
then read them back. Also use the correct SKILL strcat path construction.
"""
from __future__ import annotations
from pathlib import Path
from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
NETDIR = "/nfs/ug/homes-0/g/guanhao7/simulation/harry_guan_ece1392_2026/tb_SBD_top/maestro/results/maestro/ExplorerRun.0/1/harry_guan_ece1392_2026_tb_SBD_top_1/netlist"
# Parent directory for output (guaranteed writable and NFS-accessible)
SIMBASE = "/nfs/ug/homes-0/g/guanhao7/simulation"

def E(ws, expr):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"__error__": str(ex)}

def ok(v):
    return v is not None and not isinstance(v, dict) and v != "nil"

def skill_infile_read(ws, fpath, maxlines=300):
    # Use setq to store the path to avoid inline string length limit issues
    E(ws, f'setq(iskReadPath "{fpath}")')
    expr = """
    let((pp buf lines n)
        n = 0
        pp = infile(iskReadPath)
        if(pp then
            buf = readline(pp)
            while(buf != nil && n < 300
                lines = cons(buf lines)
                n = n + 1
                buf = readline(pp)
            )
            close(pp)
            reverse(lines)
        else
            list(strcat("INFILE_FAILED:" iskReadPath))
        )
    )
    """
    r = E(ws, expr)
    if ok(r) and isinstance(r, list):
        return [str(x) for x in r[:maxlines]]
    return [f"ERROR_READ: {r}"]

def main():
    ws = Workspace.open(5055)

    # Use the simulation directory as output (definitely NFS accessible)
    OUTDIR = f"{NETDIR}"   # write into the netlist dir itself (should be writable)
    vos_out   = f"{OUTDIR}/isk_vos_grep.txt"
    tau_out   = f"{OUTDIR}/isk_tau_grep.txt"
    dv_out    = f"{OUTDIR}/isk_dv_cat.txt"
    stim_out  = f"{OUTDIR}/isk_stim_cat.txt"
    full_out  = f"{OUTDIR}/isk_full_grep.txt"

    # Run shell commands with output into accessible NFS path
    r1 = E(ws, f'system("grep -rn vos_var {NETDIR} > {vos_out} 2>&1")')
    r2 = E(ws, f'system("grep -rn tau_var {NETDIR} > {tau_out} 2>&1")')
    r3 = E(ws, f'system("cat {NETDIR}/.designVariables > {dv_out} 2>&1")')
    r4 = E(ws, f'system("cat {NETDIR}/.stimulusFile > {stim_out} 2>&1")')
    # Full grep of all key terms at once
    r5 = E(ws, f'system("grep -rn -E \\"vos_var|tau_var|Vrep_ILEQ|vpulse|vdc\\" {NETDIR} > {full_out} 2>&1")')
    print(f"Grep exits: vos={r1}, tau={r2}, dv.cat={r3}, stim.cat={r4}, full={r5}")

    # Read the outputs
    print(f"\n=== vos_var grep results ===")
    for l in skill_infile_read(ws, vos_out):
        print(f"  {l}")

    print(f"\n=== tau_var grep results ===")
    for l in skill_infile_read(ws, tau_out):
        print(f"  {l}")

    print(f"\n=== .designVariables ===")
    for l in skill_infile_read(ws, dv_out):
        print(f"  {l}")

    # Check file sizes from NFS
    for label, fpath in [("vos_grep", vos_out), ("tau_grep", tau_out),
                          ("dv", dv_out), ("stim", stim_out), ("full", full_out)]:
        fl = E(ws, f'fileLength("{fpath}")')
        print(f"fileLength({label}): {fl}")

    print(f"\n=== FULL combined grep (vos/tau/Vrep/vpulse/vdc) ===")
    for l in skill_infile_read(ws, full_out, maxlines=100):
        print(f"  {l}")

    # Also read .stimulusFile  
    print(f"\n=== .stimulusFile ===")
    for l in skill_infile_read(ws, stim_out, maxlines=100):
        print(f"  {l}")

if __name__ == "__main__":
    main()
