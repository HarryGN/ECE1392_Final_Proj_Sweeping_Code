"""
Minimal approach: discover SKILL working dir, then read key netlist files
using that as base. Also try to use SKILL 'gets' instead of readline.
"""
from __future__ import annotations
from pathlib import Path
from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
NETDIR = "/nfs/ug/homes-0/g/guanhao7/simulation/harry_guan_ece1392_2026/tb_SBD_top/maestro/results/maestro/ExplorerRun.0/1/harry_guan_ece1392_2026_tb_SBD_top_1/netlist"

def E(ws, expr):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"__error__": str(ex)}

def ok(v):
    return v is not None and not isinstance(v, dict) and v != "nil"

def main():
    ws = Workspace.open(5055)

    # 1. Find SKILL's current working directory and home dir
    cwd = E(ws, 'getWorkingDir()')
    home_expr = E(ws, 'getShellEnvVar("HOME")')
    user_expr = E(ws, 'getShellEnvVar("USER")')
    print(f"SKILL working dir: {cwd}")
    print(f"HOME env: {home_expr}")
    print(f"USER env: {user_expr}")

    home = str(home_expr) if ok(home_expr) else "/homes/g/guanhao7"
    dumpfile = f"{home}/isk_netlist_direct.txt"
    dumpfile2 = f"{home}/isk_dv_direct.txt"
    dumpfile3 = f"{home}/isk_stim_direct.txt"

    # 2. Grep vos_var from the entire netlist dir
    # Use full absolute paths in grep
    ret1 = E(ws, f'system("grep -rn vos_var {NETDIR} > {dumpfile} 2>&1")')
    ret2 = E(ws, f'system("cat {NETDIR}/.designVariables > {dumpfile2} 2>&1")')
    ret3 = E(ws, f'system("cat {NETDIR}/.stimulusFile > {dumpfile3} 2>&1")')
    print(f"\ngrep vos_var exit={ret1}, cat .designVariables exit={ret2}, cat .stimulusFile exit={ret3}")

    # 3. Try to read using SKILL gets instead of readline
    def skill_read_gets(ws, fpath, maxlines=100):
        expr = f"""
        let((p buf lines n)
            n = 0
            lines = list()
            p = infile("{fpath}")
            if(p then
                buf = gets(buf p)
                while(buf != nil && n < {maxlines}
                    lines = cons(buf lines)
                    n = n + 1
                    buf = gets(buf p)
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
            return [str(x) for x in r]
        return []

    print(f"\n=== grep vos_var results (from {dumpfile}) ===")
    lines = skill_read_gets(ws, dumpfile)
    if lines:
        for l in lines:
            print(f"  {l}")
    else:
        print("  (empty — trying alternate read)")
        # Try waveform probe as fallback to confirm reading works at all
        testval = E(ws, 'value(v("D_Out" ?result "tran") 1e-9)')
        print(f"  Fallback waveform read: D_Out@1n = {testval}")

    print(f"\n=== .designVariables content ===")
    lines2 = skill_read_gets(ws, dumpfile2, maxlines=80)
    for l in lines2[:50]:
        print(f"  {l}")

    print(f"\n=== .stimulusFile content ===")
    lines3 = skill_read_gets(ws, dumpfile3, maxlines=80)
    for l in lines3[:80]:
        kw = any(k in l for k in ["vos_var","tau_var","Vrep","vdc","vpulse","vsource","bias"])
        tag = ">>>" if kw else "   "
        print(f"{tag}  {l}")

    # 4. Use SKILL's fileLength to check if the files have content
    for fpath in [dumpfile, dumpfile2, dumpfile3]:
        fl = E(ws, f'fileLength("{fpath}")')
        print(f"\nfileLength({fpath.split('/')[-1]}): {fl}")

if __name__ == "__main__":
    main()
