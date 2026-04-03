"""
Check netlist directory contents and try to get simulation working.
Use shell_output to capture stdout from system commands.
"""
from __future__ import annotations
import time
from skillbridge import Workspace


def E(ws, expr: str):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"__error__": str(ex)}


def shell(ws, cmd):
    """Run shell command and capture output to temp file."""
    tmp = "/tmp/skill_out.txt"
    E(ws, f'system("({cmd}) > {tmp} 2>&1")')
    r = E(ws, f'lsprintf("%s" piport(fname:{tmp}))')
    if r and r != "nil":
        return r
    # fallback: use shell to cat
    return E(ws, f'shell("{cmd}")')


def main():
    ws = Workspace.open(5055)

    nd = "/nfs/ug/homes-0/g/guanhao7/simulation/harry_guan_ece1392_2026/tb_SBD_top/maestro/results/maestro/.tmpADEDir_guanhao7/harry_guan_ece1392_2026_tb_SBD_top_1/harry_guan_ece1392_2026_tb_SBD_top_schematic_spectre/netlist"

    print("1. Check netlist dir exists:")
    r = E(ws, f'isDir("{nd}")')
    print(f"  isDir => {r}")
    
    parent = "/".join(nd.split("/")[:-1])
    r = E(ws, f'isDir("{parent}")')
    print(f"  parent isDir => {r}")

    # Check what's in the results directory
    rd = "/nfs/ug/homes-0/g/guanhao7/simulation/harry_guan_ece1392_2026/tb_SBD_top/maestro/results/maestro/ExplorerRun.0/1/harry_guan_ece1392_2026_tb_SBD_top_1"
    r = E(ws, f'isDir("{rd}")')
    print(f"  results dir isDir => {r}")

    # List results subfolders
    print("\n2. Results dir contents:")
    r = E(ws, f'getDirFiles("{rd}")')
    print(f"  => {r}")

    # Check if psf directory exists (where results are stored)
    psf = rd + "/psf"
    r = E(ws, f'isDir("{psf}")')
    print(f"  psf dir => {r}")

    # Try to open the results explicitly
    print("\n3. Open results from psf path:")
    r = E(ws, f'openResults("{rd}")')
    print(f"  openResults => {r}")
    
    r = E(ws, 'selectResults(?result "tran")')
    print(f"  selectResults tran => {r}")
    
    if r and r != "nil" and r is not None:
        p = E(ws, f'value(v("TX_0_OUT_PAD") 3e-9)')
        rep = E(ws, f'value(v("TX_0_OUT_REP") 3e-9)')
        print(f"  PAD={p}  REP={rep}")

    # Try sevRunEngine with session
    print("\n4. sevRunEngine with session:")
    r = E(ws, 'sevRunEngine(asiGetCurrentSession())')
    print(f"  => {r}")

    # Try maeRunSimulation differently
    print("\n5. maeRunSimulation variations:")
    r = E(ws, 'maeRunSimulation()')
    print(f"  maeRunSimulation() => {r}")
    
    # Check sevSession
    print("\n6. Session exploration:")
    r = E(ws, 'type(asiGetCurrentSession())')
    print(f"  type => {r}")
    r = E(ws, 'asiGetCurrentSession()~>??')
    print(f"  session fields => {r}")

    # Check the tool - maybe the test/corner needs to be set
    print("\n7. asiGetToolName:")
    r = E(ws, 'asiGetToolName(asiGetCurrentSession())')
    print(f"  tool => {r}")
    
    r = E(ws, 'asiGetSimulator(asiGetCurrentSession())')
    print(f"  simulator => {r}")

    r = E(ws, 'asiGetAnalysisList(asiGetCurrentSession())')
    print(f"  analyses => {r}")

    # Check environment
    print("\n8. asiGetEnvOptionVal:")
    r = E(ws, 'asiGetEnvOptionVal(asiGetCurrentSession() "resultDir")')
    print(f"  resultDir => {r}")

    # Try to explicitly set up and run
    print("\n9. Explicit setup-and-run sequence:")
    sess = 'asiGetCurrentSession()'
    
    # Set variables
    E(ws, f'asiSetDesignVarVal({sess} "nfin_REP" "2")')
    E(ws, f'asiSetDesignVarVal({sess} "nfin_MAIN" "2")')
    
    # Generate netlist
    r = E(ws, f'asiGenerateNetlist({sess})')
    print(f"  generateNetlist => {r}")
    
    # Check if netlist now exists
    r = E(ws, f'isFile("{nd}/netlist")')
    print(f"  netlist file exists => {r}")
    
    # Try getDirFiles on netlist parent
    r = E(ws, f'getDirFiles("{parent}")')
    print(f"  netlist parent contents => {r}")
    
    # Run
    r = ws["asiRunSimulation"](ws["asiGetCurrentSession"]())
    print(f"  asiRunSimulation => {r}")
    
    time.sleep(5)
    
    r = E(ws, 'selectResults(?result "tran")')
    print(f"  selectResults tran => {r}")
    
    p = E(ws, f'value(v("TX_0_OUT_PAD" ?result "tran") 3e-9)')
    rep = E(ws, f'value(v("TX_0_OUT_REP" ?result "tran") 3e-9)')
    print(f"  PAD={p}  REP={rep}")

    # Restore
    E(ws, f'asiSetDesignVarVal({sess} "nfin_REP" "13")')
    E(ws, f'asiSetDesignVarVal({sess} "nfin_REP_BTM" "7")')

    print("\n[DONE]")


if __name__ == "__main__":
    main()
