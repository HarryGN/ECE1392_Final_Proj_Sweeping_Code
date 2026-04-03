"""
Read netlist files by writing to home directory (vs /tmp which seems inaccessible),
and also check netlistObject slots for the design file.
"""
from __future__ import annotations
from pathlib import Path
from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
NETDIR = "/nfs/ug/homes-0/g/guanhao7/simulation/harry_guan_ece1392_2026/tb_SBD_top/maestro/results/maestro/ExplorerRun.0/1/harry_guan_ece1392_2026_tb_SBD_top_1/netlist"
HOME = "/homes/g/guanhao7"
OUTFILE = f"{HOME}/isk_netlist_dump.txt"

def E(ws, expr):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"__error__": str(ex)}

def ok(v):
    return v is not None and not isinstance(v, dict) and v != "nil"

def read_home_file(ws, path, max_lines=200):
    expr = f"""
    let((p line lines)
        p = infile("{path}")
        if(p then
            while((line = readline(p)) lines = cons(line lines))
            close(p)
            reverse(lines)
        else
            list("FILE_NOT_FOUND")
        )
    )
    """
    r = E(ws, expr)
    if ok(r) and isinstance(r, list):
        return [str(x) for x in r[:max_lines]]
    return []

def main():
    ws = Workspace.open(5055)

    # 1. Confirm netlistObject design file
    print("=== netlistObject slots ===")
    for slot in ["designFileName", "controlFileName", "netlistHeaderFileName",
                 "netlistFooterFileName", "rootFile"]:
        v = E(ws, f'asiGetCurrentSession()~>netlistObject~>{slot}')
        print(f"  {slot}: {v}")

    # 2. Get the actual design netlist file path
    design_file = E(ws, 'asiGetCurrentSession()~>netlistObject~>designFileName')
    if ok(design_file):
        print(f"\nMain design file: {design_file}")
        # Read it via grep to home file
        E(ws, f'setq(iskNetDir "{NETDIR}")')
        for keyword, outfile in [
            ("vos_var",   f"{HOME}/isk_vos.txt"),
            ("tau_var",   f"{HOME}/isk_tau.txt"),
            ("Vrep_ILEQ", f"{HOME}/isk_vrep.txt"),
        ]:
            ret = E(ws, f'system(strcat("grep -n {keyword} {str(design_file)} > {outfile} 2>&1"))')
            print(f"\ngrep {keyword} in {design_file}: exit={ret}")
            lines = read_home_file(ws, outfile)
            if lines and lines[0] != "FILE_NOT_FOUND":
                for l in lines[:30]:
                    print(f"  {l}")
            else:
                print(f"  (no hits or file not found)")

    # 3. Dump the design file itself (top 150 lines focusing on sources)
    print(f"\n=== Design netlist content (first 150 lines) ===")
    if ok(design_file):
        cat_out = f"{HOME}/isk_designfile.txt"
        E(ws, f'system(strcat("cat {str(design_file)} > {cat_out} 2>&1"))')
        lines = read_home_file(ws, cat_out, max_lines=150)
        if lines and lines[0] != "FILE_NOT_FOUND":
            for i, l in enumerate(lines):
                kw_hi = any(k in l for k in ["vos_var", "tau_var", "Vrep", "bias", "vsource", "vdc", "vpulse", "Vin"])
                tag = ">>>" if kw_hi else "   "
                print(f"{tag} {i+1:3d}: {l}")

    # 4. Try netlist the hierarchy .designVariables file
    dv_path = f"{NETDIR}/.designVariables"
    cat_out = f"{HOME}/isk_dv.txt"
    ret = E(ws, f'system("cat {dv_path} > {cat_out} 2>&1")')
    print(f"\n=== .designVariables (cat exit={ret}) ===")
    lines = read_home_file(ws, cat_out)
    for l in lines[:50]:
        print(f"  {l}")

    # 5. Try .stimulusFile
    stim_path = f"{NETDIR}/.stimulusFile"
    cat_out2 = f"{HOME}/isk_stim.txt"
    ret = E(ws, f'system("cat {stim_path} > {cat_out2} 2>&1")')
    print(f"\n=== .stimulusFile (cat exit={ret}) ===")
    lines = read_home_file(ws, cat_out2)
    for l in lines[:80]:
        kw_hi = any(k in l for k in ["vos_var", "tau_var", "Vrep", "bias", "vdc", "vpulse", "Vin"])
        tag = ">>>" if kw_hi else "   "
        print(f"{tag}  {l}")

if __name__ == "__main__":
    main()
