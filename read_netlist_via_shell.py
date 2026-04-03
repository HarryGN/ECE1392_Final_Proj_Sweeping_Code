"""
Use SKILL shell commands and alternative read methods to read netlist files.
Falls back to SSH-style approach via SKILL system().
"""
from __future__ import annotations
import json
from pathlib import Path
from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
NETLIST_DIR = "/nfs/ug/homes-0/g/guanhao7/simulation/harry_guan_ece1392_2026/tb_SBD_top/maestro/results/maestro/ExplorerRun.0/1/harry_guan_ece1392_2026_tb_SBD_top_1/netlist"

def E(ws, expr):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"__error__": str(ex)}

def ok(v):
    return v is not None and not isinstance(v, dict) and v != "nil"

def main():
    ws = Workspace.open(5055)

    # Method 1: SKILL system() to run shell commands
    # Write cat output to a temp file, then read via infile
    tmpfile = "/tmp/isf_netlist_dump.txt"

    files_to_check = [
        f"{NETLIST_DIR}/.stimulusFile",
        f"{NETLIST_DIR}/.designVariables",
        f"{NETLIST_DIR}/.tb_SBD_top.parameters",
        f"{NETLIST_DIR}/input.scs",
        f"{NETLIST_DIR}/netlist",
        f"{NETLIST_DIR}/spectre.inp",
    ]

    # Combine all files into one cat command that writes to temp
    cat_cmd = "cat " + " ".join(f'"{f}"' for f in files_to_check) + f" > {tmpfile} 2>&1"
    print(f"Running: {cat_cmd}")
    ret = E(ws, f'system("{cat_cmd}")')
    print(f"system() return: {ret}")

    # Try to read the temp file using SKILL infile
    expr = f"""
    let((p line lines)
        p = infile("{tmpfile}")
        if(p then
            while((line = readline(p))
                lines = cons(line lines)
            )
            close(p)
            reverse(lines)
        else
            list("FILE_NOT_FOUND")
        )
    )
    """
    r = E(ws, expr)
    if ok(r) and isinstance(r, list) and len(r) > 0:
        lines = [str(x) for x in r]
        print(f"\nRead {len(lines)} lines from combined netlist dump:")
        kw = ["vos_var", "tau_var", "tau", "vrep", "Vrep", "bias", "vsource", "vdc", "vpulse", "delay"]
        for i, line in enumerate(lines):
            is_hi = any(k.lower() in line.lower() for k in kw)
            tag = ">>>" if is_hi else "   "
            print(f"{tag} {i+1:4d}: {line.rstrip()}")

        vos_found = any("vos_var" in l for l in lines)
        tau_found = any("tau_var" in l for l in lines)
        print(f"\nvos_var in dump: {vos_found}")
        print(f"tau_var in dump: {tau_found}")

        out = ROOT / "combined_netlist_dump.txt"
        out.write_text("\n".join(lines), encoding="utf-8")
        print(f"Saved -> {out}")
    else:
        print(f"Could not read temp file, got: {r}")

        # Method 2: Use SKILL's ocnXL functions
        print("\n--- Trying ADE-X / Maestro API ---")
        # Try reading design variables from ADE
        dv = E(ws, "asiGetDesignVarList(asiGetCurrentSession())")
        print(f"Design vars: {dv}")

        # Try reading the parameters file path from session
        p1 = E(ws, "asiGetCurrentSession()~>simDirectory")
        p2 = E(ws, "asiGetCurrentSession()~>netlistPath")
        p3 = E(ws, "car(asiGetCurrentSession()~>analyses)~>stopTime")
        print(f"simDirectory: {p1}")
        print(f"netlistPath: {p2}")
        print(f"stop time: {p3}")

        # Try grep via system
        grep_cmd = f"grep -n 'vos_var\\|tau_var\\|Vrep' {NETLIST_DIR}/* {NETLIST_DIR}/.* 2>/dev/null > {tmpfile}"
        E(ws, f'system("{grep_cmd}")')
        r2 = E(ws, f"""
        let((p line lines)
            p = infile("{tmpfile}")
            if(p then
                while((line = readline(p))
                    lines = cons(line lines)
                )
                close(p)
                reverse(lines)
            else
                list("GREP_EMPTY")
            )
        )
        """)
        if ok(r2) and isinstance(r2, list):
            print("\nGrep results (vos_var/tau_var/Vrep):")
            for line in r2:
                print(f"  {line}")
        else:
            print(f"Grep result: {r2}")

if __name__ == "__main__":
    main()
