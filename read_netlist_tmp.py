"""
Read netlist using SKILL system() + infile on /tmp/ (local disk, avoids NFS issue).
"""
from __future__ import annotations
import time
from skillbridge import Workspace

NETDIR  = "/nfs/ug/homes-0/g/guanhao7/simulation/harry_guan_ece1392_2026/tb_SBD_top/maestro/results/maestro/ExplorerRun.0/1/harry_guan_ece1392_2026_tb_SBD_top_1/netlist"
NETFILE = f"{NETDIR}/netlist"
TMP     = "/tmp/nl_read.txt"


def E(ws, expr):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"__error__": str(ex)}


def skill_read_file(ws, path: str) -> str | None:
    """Read a file via SKILL infile/readline."""
    lines = []
    E(ws, f'let((fp) fp=infile("{path}") when(fp loop(let((ln readline(fp)) unless(ln break()) lines=cons(ln lines))) close(fp)) lines)')
    # Simpler approach: use SKILL to read file content
    result = E(ws, f'''
let((fp lines ln)
  fp = infile("{path}")
  if(fp then
    lines = ""
    while(t
      ln = readline(fp)
      unless(ln return(lines))
      lines = strcat(lines ln "\\n")
    )
    close(fp)
    lines
  else
    "FILE_NOT_FOUND"
  )
)
''')
    return result


def main():
    ws = Workspace.open(5055)

    # 1. vos_var grep
    print("=== grep vos_var -> /tmp/nl_read.txt ===")
    r = E(ws, f'system("grep -i vos_var {NETFILE} > {TMP} 2>&1 ; echo exitcode=$?")')
    print(f"  system() rc: {r}")
    time.sleep(1)

    print("  Reading via SKILL infile ...")
    content = skill_read_file(ws, TMP)
    print(f"  -> {repr(content)[:500]}")

    # 2. ILEQ grep
    print("\n=== grep ILEQ -> /tmp/nl_read.txt ===")
    r2 = E(ws, f'system("grep ILEQ {NETFILE} > {TMP} 2>&1 ; echo exitcode=$?")')
    print(f"  system() rc: {r2}")
    time.sleep(1)
    c2 = skill_read_file(ws, TMP)
    print(f"  -> {repr(c2)[:500]}")

    # 3. head of netlist
    print("\n=== head -60 netlist -> /tmp/nl_read.txt ===")
    r3 = E(ws, f'system("head -60 {NETFILE} > {TMP} 2>&1")')
    print(f"  system() rc: {r3}")
    time.sleep(1)
    c3 = skill_read_file(ws, TMP)
    print(f"  -> {repr(c3)[:2000]}")

    # 4. Also try fileLength on TMP to see if it was written
    print("\n=== fileLength checks ===")
    fl1 = E(ws, f'fileLength("{TMP}")')
    print(f"  {TMP} fileLength: {fl1}")
    fl2 = E(ws, f'fileLength("{NETFILE}")')
    print(f"  {NETFILE} fileLength: {fl2}")


if __name__ == "__main__":
    main()
