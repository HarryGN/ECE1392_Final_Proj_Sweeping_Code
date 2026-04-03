"""
Read the Spectre/SPICE netlist from the remote simulation directory
to find: (1) which source drives Vrep_ILEQ, (2) does 'vos_var' appear anywhere.
"""
from __future__ import annotations
import json
from pathlib import Path
from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")

RESULTS_BASE = "/nfs/ug/homes-0/g/guanhao7/simulation/harry_guan_ece1392_2026/tb_SBD_top/maestro/results/maestro/ExplorerRun.0/1/harry_guan_ece1392_2026_tb_SBD_top_1"

def E(ws, expr):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"__error__": str(ex)}

def ok(v):
    return v is not None and not isinstance(v, dict) and v != "nil"

def skill_listdir(ws, path):
    r = E(ws, f'getDirFiles("{path}")')
    if ok(r) and isinstance(r, list):
        return [str(x) for x in r]
    return []

def skill_readfile(ws, path, max_lines=300):
    """Read a remote file line by line via SKILL infile."""
    lines = []
    expr = f"""
    let((p line lines)
        p = infile("{path}")
        if(p then
            while((line = readline(p))
                lines = cons(line lines)
            )
            close(p)
            reverse(lines)
        else
            nil
        )
    )
    """
    r = E(ws, expr)
    if ok(r) and isinstance(r, list):
        return [str(x) for x in r[:max_lines]]
    return []

def main():
    ws = Workspace.open(5055)

    # 1. Find netlist file
    print(f"Searching in: {RESULTS_BASE}")
    
    entries = skill_listdir(ws, RESULTS_BASE)
    print(f"Top-level entries: {entries[:20]}")

    # Look for netlist directory
    for subdir in ["netlist", "spectre", "input.scs", "netlist.scs"]:
        path = f"{RESULTS_BASE}/{subdir}"
        sub = skill_listdir(ws, path)
        if sub:
            print(f"\n{path}/  ->  {sub}")

    # Common netlist paths
    candidate_netlists = [
        f"{RESULTS_BASE}/netlist/netlist",
        f"{RESULTS_BASE}/netlist/input.scs",
        f"{RESULTS_BASE}/input.scs",
        f"{RESULTS_BASE}/netlist",
    ]

    netlist_lines = []
    found_path = None
    for cpath in candidate_netlists:
        lines = skill_readfile(ws, cpath, max_lines=500)
        if lines:
            found_path = cpath
            netlist_lines = lines
            print(f"\nFound netlist at: {cpath} ({len(lines)} lines)")
            break

    if not netlist_lines:
        # Try to find it by listing parent dirs
        parent = "/nfs/ug/homes-0/g/guanhao7/simulation/harry_guan_ece1392_2026/tb_SBD_top"
        parent_entries = skill_listdir(ws, parent)
        print(f"\nParent dir entries: {parent_entries}")

        # Try going up to find the current run's netlist
        for maybe in [
            "/nfs/ug/homes-0/g/guanhao7/simulation/harry_guan_ece1392_2026/tb_SBD_top/spectre/schematic/netlist/netlist",
            "/nfs/ug/homes-0/g/guanhao7/simulation/harry_guan_ece1392_2026/tb_SBD_top/spectre/schematic/netlist/input.scs",
        ]:
            lines = skill_readfile(ws, maybe, max_lines=500)
            if lines:
                found_path = maybe
                netlist_lines = lines
                print(f"\nFound netlist at: {maybe}")
                break

    if netlist_lines:
        print(f"\n=== NETLIST CONTENTS ({found_path}) ===")
        # Print all lines, highlight lines containing vos_var, Vrep, tau
        keywords = ["vos_var", "vrep", "Vrep", "tau", "TAU", "VOS", "V0", "V1", "vsin",
                    "vpulse", "vdc", "bias", "BIAS"]
        highlight_lines = []
        for i, line in enumerate(netlist_lines):
            lower = line.lower()
            is_highlight = any(k.lower() in lower for k in keywords)
            tag = ">>>" if is_highlight else "   "
            print(f"{tag} {i+1:4d}: {line.rstrip()}")
            if is_highlight:
                highlight_lines.append((i+1, line.rstrip()))

        print(f"\n=== HIGHLIGHTED (vos/vrep/tau related) ===")
        for lineno, line in highlight_lines:
            print(f"  L{lineno}: {line}")

        # Save full netlist
        out = ROOT / "netlist_dump.txt"
        out.write_text("\n".join(netlist_lines), encoding="utf-8")
        print(f"\nFull netlist -> {out}")

        # Check if vos_var appears at all
        vos_found = any("vos_var" in l for l in netlist_lines)
        tau_found = any("tau_var" in l or '"tau"' in l for l in netlist_lines)
        print(f"\n'vos_var' in netlist: {vos_found}")
        print(f"'tau_var'/'tau' in netlist: {tau_found}")

        if not vos_found:
            print("\n>>> CONFIRMED: vos_var NOT in netlist — schematic source expression not updated!")
            print(">>> Harry must open the component driving Vrep_ILEQ and set its DC value to: 0.4+vos_var")
    else:
        print("\nCould not read netlist via SKILL infile. Trying OCEAN readFile...")
        # Last resort: use evalstring with oceanReadNetlist
        r = E(ws, f'ocnReadDesignVars()')
        print(f"ocnReadDesignVars: {r}")

if __name__ == "__main__":
    main()
