from __future__ import annotations

import json
import time
from pathlib import Path

from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
OUT = ROOT / "scan_vos_var_blocking_result.json"

VOS_LIST = [-0.2, -0.1, -0.05, 0.0, 0.05, 0.1, 0.2]
T_SAMPLES = [130e-12, 1e-9]
NODES = [
    "OUT_PAD",
    "Vin_ILEQ",
    "Vin_ILEQ0",
    "Vin_ILEQ1",
    "net2",
    "net3",
    "M8:g",
]


def E(ws, expr: str):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"err": str(ex), "expr": expr}


def is_ok(v):
    return v is not None and not isinstance(v, dict) and v != "nil"


def set_var(ws, name: str, value: str):
    E(ws, f'asiSetDesignVarVal(asiGetCurrentSession() "{name}" "{value}")')


def run_tran(ws, sess):
    E(ws, "asiChangeAnalysis(asiGetCurrentSession() ?name 'tran ?enable t)")
    E(ws, "asiGenerateNetlist(asiGetCurrentSession())")
    try:
        ws["asiNetlist"](sess)
    except Exception:
        pass
    ws["asiRunSimulation"](sess)

    # wait until results are readable
    for _ in range(30):
        probe = E(ws, 'value(v("D_Out" ?result "tran") 1n)')
        if is_ok(probe):
            return
        time.sleep(0.2)


def read_node(ws, node: str, t: float):
    v = E(ws, f'value(v("{node}" ?result "tran") {t:.6e})')
    if is_ok(v):
        try:
            return float(str(v))
        except Exception:
            return None
    return None


def main():
    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()

    # Keep tau fixed; source expression should already include 108p + tau_var in schematic.
    set_var(ws, "tau", "0")

    all_rows = []

    # First run vos=0 as reference
    set_var(ws, "vos_var", "0")
    run_tran(ws, sess)

    ref = {}
    for t in T_SAMPLES:
        tref = f"{t:.3e}"
        ref[tref] = {}
        for n in NODES:
            ref[tref][n] = read_node(ws, n, t)

    print("\n=== Reference (vos_var=0) ===")
    for t in T_SAMPLES:
        tref = f"{t:.3e}"
        print(f"t={t*1e12:.1f} ps")
        for n in NODES:
            print(f"  {n:10s} = {ref[tref][n]}")

    print("\n=== Sweep vos_var and print delta ===")
    for vos in VOS_LIST:
        set_var(ws, "vos_var", f"{vos:.6e}")
        run_tran(ws, sess)

        row = {"vos_var": vos, "samples": {}}
        print(f"\nvos_var = {vos:+.3f} V")
        for t in T_SAMPLES:
            tref = f"{t:.3e}"
            row["samples"][tref] = {}
            print(f"  t={t*1e12:.1f} ps")
            for n in NODES:
                v = read_node(ws, n, t)
                v0 = ref[tref][n]
                dv = None if (v is None or v0 is None) else (v - v0)
                row["samples"][tref][n] = {"value": v, "delta_vs_vos0": dv}
                print(f"    {n:10s}: value={v}   delta={dv}")
        all_rows.append(row)

    payload = {
        "note": "If OUT_PAD delta follows vos_var while Vin_ILEQ*/net2/net3 deltas stay ~0, coupling cap is blocking.",
        "reference_vos0": ref,
        "rows": all_rows,
    }
    OUT.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"\nSaved -> {OUT}")


if __name__ == "__main__":
    main()
