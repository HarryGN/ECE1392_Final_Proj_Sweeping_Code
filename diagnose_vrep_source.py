"""
Diagnostic: 
1. Test SKILL infile with /tmp/ using correct idiom
2. Read actual Vrep/Vin source DC parameters from schematic via dbOpenCellViewByType
3. Check the actual netlisted parameter value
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


def main():
    ws = Workspace.open(5055)

    # -----------------------------------------------------------
    # TEST 1: Can SKILL infile read /tmp/ at all?
    # -----------------------------------------------------------
    print("=== TEST 1: SKILL infile self-test ===")
    # Write a known string to /tmp/skill_selftest.txt
    rc = E(ws, 'system("echo HELLO_FROM_SKILL > /tmp/skill_selftest.txt")')
    print(f"  write rc: {rc}")
    time.sleep(0.5)
    # Read it back with correct SKILL idiom: while(ln = readline(fp) ...)
    content = E(ws, '''
let((fp lines ln)
  fp = infile("/tmp/skill_selftest.txt")
  if(fp then
    lines = ""
    while(ln = readline(fp)
      lines = strcat(lines ln "\\n")
    )
    close(fp)
    lines
  else
    "INFILE_OPEN_FAILED"
  )
)
''')
    print(f"  self-test read: {repr(content)}")

    # -----------------------------------------------------------
    # TEST 2: Read the grep output from /tmp/nl_read.txt
    # -----------------------------------------------------------
    print("\n=== TEST 2: Read /tmp/nl_read.txt (3046 bytes) ===")
    # Re-run the grep first to make sure file is fresh
    E(ws, f'system("grep -i vos_var {NETFILE} > {TMP} 2>&1")')
    time.sleep(0.5)
    content2 = E(ws, f'''
let((fp lines ln)
  fp = infile("{TMP}")
  if(fp then
    lines = ""
    while(ln = readline(fp)
      lines = strcat(lines ln "\\n")
    )
    close(fp)
    lines
  else
    "INFILE_OPEN_FAILED"
  )
)
''')
    print(f"  vos_var grep result: {repr(content2)[:600]}")

    # -----------------------------------------------------------
    # TEST 3: Read ILEQ lines from netlist
    # -----------------------------------------------------------
    print("\n=== TEST 3: ILEQ lines from netlist ===")
    E(ws, f'system("grep ILEQ {NETFILE} > {TMP} 2>&1")')
    time.sleep(0.5)
    content3 = E(ws, f'''
let((fp lines ln)
  fp = infile("{TMP}")
  if(fp then
    lines = ""
    while(ln = readline(fp)
      lines = strcat(lines ln "\\n")
    )
    close(fp)
    lines
  else
    "INFILE_OPEN_FAILED"
  )
)
''')
    print(f"  ILEQ grep result: {repr(content3)[:800]}")

    # -----------------------------------------------------------
    # TEST 4: Head of netlist
    # -----------------------------------------------------------
    print("\n=== TEST 4: head -40 of netlist ===")
    E(ws, f'system("head -40 {NETFILE} > {TMP} 2>&1")')
    time.sleep(0.5)
    content4 = E(ws, f'''
let((fp lines ln)
  fp = infile("{TMP}")
  if(fp then
    lines = ""
    while(ln = readline(fp)
      lines = strcat(lines ln "\\n")
    )
    close(fp)
    lines
  else
    "INFILE_OPEN_FAILED"
  )
)
''')
    print(f"  head: {repr(content4)[:2000]}")

    # -----------------------------------------------------------
    # TEST 5: Try to open testbench schematic and read Vrep source
    # -----------------------------------------------------------
    print("\n=== TEST 5: Find Vrep source via schematic db ===")
    # Try different library/cell combos
    for lib, cell in [
        ("harry_guan_ece1392_2026", "tb_SBD_top"),
        ("harry_guan_ece1392_2026", "SBD_top"),
        ("harry_guan_ece1392_2026", "tb_SBD"),
    ]:
        cv = E(ws, f'dbOpenCellViewByType("{lib}" "{cell}" "schematic" "schematic" "r")')
        print(f"  [{lib}/{cell}] cv: {repr(cv)[:80]}")
        if cv and cv != "nil" and isinstance(cv, str) and "__error__" not in cv:
            # Enumerate instances
            insts = E(ws, f'cv~>instances~>name')
            print(f"    instances: {repr(insts)[:200]}")
            # Look for vsource instances
            masters = E(ws, f'cv~>instances~>master~>name')
            print(f"    masters: {repr(masters)[:200]}")


if __name__ == "__main__":
    main()
