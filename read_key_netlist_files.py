"""
Read the specific netlist files that reveal source topology:
- .stimulusFile: step/pulse source definitions
- .designVariables: parameter bindings
- .tb_SBD_top.parameters: testbench parameters
- input.scs: top-level netlist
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

def skill_readfile(ws, path, max_lines=500):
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

def print_file(ws, name, path, keywords=None):
    lines = skill_readfile(ws, path)
    if not lines:
        print(f"\n[{name}] --- EMPTY or NOT FOUND ---")
        return []
    print(f"\n{'='*60}")
    print(f"[{name}] ({len(lines)} lines)")
    print(f"Path: {path}")
    print('='*60)
    for i, line in enumerate(lines):
        is_hi = keywords and any(k.lower() in line.lower() for k in keywords)
        tag = ">>>" if is_hi else "   "
        print(f"{tag} {i+1:4d}: {line.rstrip()}")
    return lines

def main():
    ws = Workspace.open(5055)

    kw = ["vos_var", "tau_var", "tau", "vrep", "Vrep", "vin_ileq", "Vin_ILEQ",
          "bias", "dc=", "vdc", "vpulse", "vsource", "vsin", "delay", "pulse"]

    all_results = {}

    # Priority files to read
    files = [
        ("stimulusFile",        f"{NETLIST_DIR}/.stimulusFile"),
        ("designVariables",     f"{NETLIST_DIR}/.designVariables"),
        ("tb_SBD_top.params",   f"{NETLIST_DIR}/.tb_SBD_top.parameters"),
        ("C_ILEQ.params",       f"{NETLIST_DIR}/.C_ILEQ.parameters"),
        ("input.scs",           f"{NETLIST_DIR}/input.scs"),
        ("netlist",             f"{NETLIST_DIR}/netlist"),
        ("controlStatements",   f"{NETLIST_DIR}/.controlStatements"),
    ]

    for label, path in files:
        lines = print_file(ws, label, path, keywords=kw)
        if lines:
            all_results[label] = lines

    # Summary: does vos_var appear anywhere?
    print("\n" + "="*60)
    print("SUMMARY: vos_var / tau_var occurrences")
    print("="*60)
    for label, lines in all_results.items():
        vos_lines = [(i+1, l) for i,l in enumerate(lines) if "vos_var" in l]
        tau_lines = [(i+1, l) for i,l in enumerate(lines) if "tau_var" in l]
        if vos_lines or tau_lines:
            print(f"\n  [{label}]")
            for lineno, line in vos_lines:
                print(f"    vos_var L{lineno}: {line.rstrip()}")
            for lineno, line in tau_lines:
                print(f"    tau_var L{lineno}: {line.rstrip()}")

    any_vos = any("vos_var" in l for lines in all_results.values() for l in lines)
    any_tau = any("tau_var" in l for lines in all_results.values() for l in lines)
    print(f"\nvos_var found anywhere in netlists: {any_vos}")
    print(f"tau_var found anywhere in netlists: {any_tau}")

    out = ROOT / "netlist_key_files.json"
    out.write_text(json.dumps(all_results, indent=2), encoding="utf-8")
    print(f"\nFull results -> {out}")

if __name__ == "__main__":
    main()
