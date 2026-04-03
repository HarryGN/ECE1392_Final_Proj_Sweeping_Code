"""
Debug waveform access. results() shows tran exists but selectResults returns None.
Try different ways to access waveforms.
"""
from __future__ import annotations
import time
from skillbridge import Workspace


def E(ws, expr: str):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"__error__": str(ex)}


def main():
    ws = Workspace.open(5055)

    base = "/nfs/ug/homes-0/g/guanhao7/simulation/harry_guan_ece1392_2026/tb_SBD_top/maestro/results/maestro"
    rd = f"{base}/ExplorerRun.0/1/harry_guan_ece1392_2026_tb_SBD_top_1"

    print("="*80)
    print("WAVEFORM ACCESS DEBUG")
    print("="*80)

    # Open results
    r = E(ws, f'openResults("{rd}")')
    print(f"openResults => {r}")

    # Check results list
    r = E(ws, 'results()')
    print(f"results() => {r}")

    # Try selectResult (singular)
    print("\n1. selectResult variations:")
    r = E(ws, "selectResult('tran)")
    print(f"  selectResult('tran) => {r}")

    r = E(ws, 'selectResult("tran")')
    print(f'  selectResult("tran") => {r}')

    r = E(ws, 'selectResults("tran")')
    print(f'  selectResults("tran") => {r}')

    # Try without keyword
    r = E(ws, 'selectResults("tran" ?result "tran")')
    print(f'  selectResults("tran" ?result "tran") => {r}')

    # Try to get signal list
    print("\n2. Signal list from tran:")
    r = E(ws, "outputs('tran)")
    print(f"  outputs('tran) => {r}")

    r = E(ws, 'outputs("tran")')
    print(f'  outputs("tran") => {r}')

    # Try getData
    print("\n3. getData:")
    r = E(ws, 'getData("TX_0_OUT_PAD" ?result "tran")')
    print(f"  getData => {r}")

    r = E(ws, "getData('TX_0_OUT_PAD)")
    print(f"  getData('TX_0_OUT_PAD) => {r}")

    # Try v() with different result specifications
    print("\n4. v() variations:")
    r = E(ws, 'v("TX_0_OUT_PAD")')
    print(f'  v("TX_0_OUT_PAD") => {r}')

    r = E(ws, 'v("TX_0_OUT_PAD" ?result "tran")')
    print(f'  v(PAD ?result tran) => {r}')

    r = E(ws, 'VT("TX_0_OUT_PAD")')
    print(f'  VT("TX_0_OUT_PAD") => {r}')

    # Check PSF directory
    print("\n5. PSF directory contents:")
    psf = f"{rd}/psf"
    r = E(ws, f'isDir("{psf}")')
    print(f"  psf exists: {r}")
    if r == True:
        dr = E(ws, f'getDirFiles("{psf}")')
        print(f"  psf contents: {dr}")

    # Check for tran.tran file
    print("\n6. Look for tran result files:")
    r = E(ws, f'isFile("{psf}/tran.tran")')
    print(f"  tran.tran: {r}")
    r = E(ws, f'isFile("{psf}/tran.tran.tran")')
    print(f"  tran.tran.tran: {r}")

    # Check psf subdir
    for sub in ["psf", "results", "tran"]:
        p = f"{psf}/{sub}"
        r = E(ws, f'isDir("{p}")')
        if r == True:
            dr = E(ws, f'getDirFiles("{p}")')
            print(f"  {sub}/: {dr}")

    # Maybe the tran results are in the netlist dir not the psf dir
    netlist_psf = f"{base}/.tmpADEDir_guanhao7/harry_guan_ece1392_2026_tb_SBD_top_1/harry_guan_ece1392_2026_tb_SBD_top_schematic_spectre/psf"
    r = E(ws, f'isDir("{netlist_psf}")')
    print(f"\n7. Netlist area psf: {r}")
    if r == True:
        dr = E(ws, f'getDirFiles("{netlist_psf}")')
        print(f"  contents: {dr}")
    
    # Maybe results are in a different location  
    alt_psf = f"{base}/ExplorerRun.0/psf"
    r = E(ws, f'isDir("{alt_psf}")')
    print(f"\n8. ExplorerRun.0/psf: {r}")
    if r == True:
        dr = E(ws, f'getDirFiles("{alt_psf}")')
        print(f"  contents: {dr}")

    # Check wavedb
    wavedb = f"{base}/ExplorerRun.0/wavedb"
    r = E(ws, f'isDir("{wavedb}")')
    print(f"\n9. wavedb: {r}")
    if r == True:
        dr = E(ws, f'getDirFiles("{wavedb}")')
        print(f"  contents: {dr}")

    print("\n[DONE]")


if __name__ == "__main__":
    main()
