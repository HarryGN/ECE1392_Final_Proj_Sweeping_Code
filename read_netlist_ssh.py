"""
Read the Spectre netlist for the Vrep/Vin bias sources via SSH (subprocess),
bypassing the SKILL infile NFS issue.

Uses skillbridge to:
  1. Get current netlist output directory path via SKILL
  2. Use SKILL system() to write grep output to /tmp/netlist_dump.txt

Then uses subprocess to SSH and cat /tmp/netlist_dump.txt.
"""
from __future__ import annotations
import subprocess, time
from skillbridge import Workspace

REMOTE_HOST = "guanhao7@hwm.eecg.utoronto.ca"
TMP_OUT     = "/tmp/netlist_dump.txt"

# Known netlist directory from previous sessions
NETDIR = "/nfs/ug/homes-0/g/guanhao7/simulation/harry_guan_ece1392_2026/tb_SBD_top/maestro/results/maestro/ExplorerRun.0/1/harry_guan_ece1392_2026_tb_SBD_top_1/netlist"
NETFILE = f"{NETDIR}/netlist"


def E(ws, expr):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"__error__": str(ex)}


def ssh_cat(remote_path: str) -> str:
    """SSH to server and cat the file. Returns content or error string."""
    result = subprocess.run(
        ["ssh", "-o", "StrictHostKeyChecking=no", "-o", "BatchMode=yes",
         REMOTE_HOST, f"cat {remote_path}"],
        capture_output=True, text=True, timeout=15
    )
    if result.returncode != 0:
        return f"SSH ERROR (rc={result.returncode}): {result.stderr.strip()}"
    return result.stdout


def skill_grep_to_tmp(ws, pattern: str, infile: str, outfile: str):
    cmd = f"grep -i '{pattern}' {infile} > {outfile} 2>&1 ; echo exitcode=$?"
    result = E(ws, f'system("{cmd}")')
    return result


def main():
    ws = Workspace.open(5055)

    print(f"=== Checking netlist directory via SKILL ===")
    # Try to discover actual netlist path via SKILL
    skill_netdir = E(ws, 'asiGetNetlistOutputDir(asiGetCurrentSession())')
    print(f"  SKILL netlist dir: {skill_netdir}")

    # Also try the known path
    print(f"\n=== Grepping netlist for vos_var ===")
    r = skill_grep_to_tmp(ws, "vos_var", NETFILE, TMP_OUT)
    print(f"  SKILL system() result: {r}")
    time.sleep(1)

    print(f"\n=== Reading result via SSH ===")
    content = ssh_cat(TMP_OUT)
    print("--- vos_var grep results ---")
    print(content[:3000] if content else "(empty)")

    # Also grep for Vrep to see what sources exist
    print(f"\n=== Grepping netlist for 'Vrep\|ILEQ' ===")
    r2 = skill_grep_to_tmp(ws, "ILEQ\\|Vrep", NETFILE, TMP_OUT)
    print(f"  SKILL system() result: {r2}")
    time.sleep(1)
    content2 = ssh_cat(TMP_OUT)
    print("--- ILEQ/Vrep lines ---")
    print(content2[:3000] if content2 else "(empty)")

    # Also dump first 60 lines of netlist
    print(f"\n=== First 60 lines of netlist ===")
    r3 = E(ws, f'system("head -80 {NETFILE} > {TMP_OUT} 2>&1")')
    time.sleep(1)
    head = ssh_cat(TMP_OUT)
    print(head[:4000] if head else "(empty)")


if __name__ == "__main__":
    main()
