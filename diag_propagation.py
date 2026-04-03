"""
Diagnostic: verify variable propagation is working after Phase 2 kill.
Test a few extreme points with explicit diagnostics.
"""
from __future__ import annotations
import time
import numpy as np
from skillbridge import Workspace

T_STOP = 3.0e-9
T_WIN_LO = 0.0
T_WIN_HI = 0.7e-9
N_SAMPLES = 71

PAD_NODE = "TX_0_OUT_PAD"
REP_NODE = "TX_0_OUT_REP"


def E(ws, expr: str):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"__error__": str(ex)}


def is_ok(v):
    return v is not None and not isinstance(v, dict) and v != "nil"


def set_var(ws, name: str, value):
    E(ws, f'asiSetDesignVarVal(asiGetCurrentSession() "{name}" "{value}")')


def get_var(ws, name: str):
    return E(ws, f'asiGetDesignVarVal(asiGetCurrentSession() "{name}")')


def measure_swing(ws, node: str, times: np.ndarray) -> dict:
    values = []
    for t in times:
        v = E(ws, f'value(v("{node}" ?result "tran") {t:.6e})')
        try:
            values.append(float(str(v)) if is_ok(v) else np.nan)
        except Exception:
            values.append(np.nan)
    arr = np.asarray(values, dtype=float)
    good = arr[np.isfinite(arr)]
    if good.size == 0:
        return {"low": None, "high": None, "pp": None}
    low = float(np.min(good))
    high = float(np.max(good))
    return {"low": low, "high": high, "pp": high - low}


def main():
    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()
    times = np.linspace(T_WIN_LO, T_WIN_HI, N_SAMPLES)

    # Configure tran
    E(ws, f'asiChangeAnalysis(asiGetCurrentSession() ?name \'tran ?enable t ?stop "{T_STOP:.6e}" ?errpreset \'moderate)')

    print("=" * 80)
    print("DIAGNOSTIC: Variable propagation test")
    print("=" * 80)

    # Test cases: vary ONLY nfin_REP (which we know worked in Phase 1)
    test_cases = [
        {"nfin_MAIN": "2", "nfin_MAIN_BTM": "2", "nfin_REP": "2", "nfin_REP_BTM": "2"},
        {"nfin_MAIN": "2", "nfin_MAIN_BTM": "2", "nfin_REP": "20", "nfin_REP_BTM": "20"},
        {"nfin_MAIN": "20", "nfin_MAIN_BTM": "20", "nfin_REP": "2", "nfin_REP_BTM": "2"},
        {"nfin_MAIN": "20", "nfin_MAIN_BTM": "20", "nfin_REP": "20", "nfin_REP_BTM": "20"},
        {"nfin_MAIN": "20", "nfin_MAIN_BTM": "2", "nfin_REP": "2", "nfin_REP_BTM": "20"},
        {"nfin_MAIN": "2", "nfin_MAIN_BTM": "20", "nfin_REP": "2", "nfin_REP_BTM": "20"},
    ]

    for i, tc in enumerate(test_cases, 1):
        print(f"\n--- Test {i}/{len(test_cases)} ---")
        # Set variables
        for name, val in tc.items():
            set_var(ws, name, val)

        # Read back
        readback = {}
        for name in tc:
            readback[name] = get_var(ws, name)
        print(f"  Set:      {tc}")
        print(f"  Readback: {readback}")

        # Delete old results before sim
        E(ws, 'asiDeleteResults(asiGetCurrentSession())')

        # Generate netlist and run
        E(ws, "asiGenerateNetlist(asiGetCurrentSession())")
        ws["asiRunSimulation"](sess)

        # Wait for result
        ok = False
        for _ in range(90):
            p = E(ws, f'value(v("{PAD_NODE}" ?result "tran") {T_STOP:.6e})')
            if is_ok(p):
                ok = True
                break
            time.sleep(0.5)

        if not ok:
            print(f"  RESULT: FAILED (sim didn't complete)")
            continue

        pad = measure_swing(ws, PAD_NODE, times)
        rep = measure_swing(ws, REP_NODE, times)
        print(f"  PAD: [{pad['low']:.4f}, {pad['high']:.4f}] pp={pad['pp']:.4f}")
        print(f"  REP: [{rep['low']:.4f}, {rep['high']:.4f}] pp={rep['pp']:.4f}")

    # Restore
    set_var(ws, "nfin_MAIN", "2")
    set_var(ws, "nfin_MAIN_BTM", "2")
    set_var(ws, "nfin_REP", "13")
    set_var(ws, "nfin_REP_BTM", "7")
    E(ws, "asiGenerateNetlist(asiGetCurrentSession())")
    print("\n[DONE] Restored originals")


if __name__ == "__main__":
    main()
