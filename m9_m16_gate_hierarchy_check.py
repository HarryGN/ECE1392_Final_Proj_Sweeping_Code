from __future__ import annotations

import json
import numpy as np
from pathlib import Path
from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
OUT = ROOT / "m9_m16_gate_hierarchy_check.json"
F_28G = 2.8e10

candidates = [
    "M9:g", "M16:g",
    "I_ILEQ/M9:g", "I_ILEQ/M16:g",
    "ILEQ.M9:g", "ILEQ.M16:g",
    "ILEQ_M9:g", "ILEQ_M16:g",
    "xILEQ/M9:g", "xILEQ/M16:g",
]


def safe_eval(ws, expr: str):
    try:
        return ws["evalstring"](expr)
    except Exception:
        return None


def is_ok(v):
    return not isinstance(v, dict) and v is not None


def sc(v):
    if v is None:
        return None
    try:
        return complex(str(v).replace(" ", ""))
    except Exception:
        return None


def read_ac(ws, node: str, f: float):
    v = safe_eval(ws, f'value(v("{node}" ?result "ac") {f:.6e})')
    return None if not is_ok(v) else v


def set_var(ws, name: str, value: str):
    safe_eval(ws, f'asiSetDesignVarVal(asiGetCurrentSession() "{name}" "{value}")')


def run_ac(ws, sess):
    safe_eval(ws, "asiChangeAnalysis(asiGetCurrentSession() ?name 'ac ?enable t)")
    safe_eval(ws, "asiGenerateNetlist(asiGetCurrentSession())")
    try:
        ws["asiNetlist"](sess)
    except Exception:
        pass
    ws["asiRunSimulation"](sess)


def main():
    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()

    print("\n" + "="*70)
    print("M9/M16 Gate Discovery — Finding Correct Hierarchy")
    print("="*70)

    set_var(ws, "V_CTRL0", "0.8")
    set_var(ws, "V_CTRL1", "0.8")
    run_ac(ws, sess)

    result = {"candidates_tested": {}, "working_nodes": []}

    for node_name in candidates:
        val = read_ac(ws, node_name, F_28G)
        c = sc(val)
        if c is not None:
            mag = abs(c)
            phase = np.degrees(np.angle(c))
            result["candidates_tested"][node_name] = {
                "readable": True,
                "mag": mag,
                "phase_deg": phase,
            }
            result["working_nodes"].append(node_name)
            print(f"✓ {node_name:25s} → {mag:.6f} V @ {phase:7.1f}°")
        else:
            result["candidates_tested"][node_name] = {"readable": False}
            print(f"✗ {node_name:25s} → UNREADABLE")

    # If found both gates, check phase relationship
    working = result["working_nodes"]
    if len(working) >= 2:
        # Try to pair them
        m9_node = None
        m16_node = None
        for n in working:
            if "9" in n and "16" not in n:
                m9_node = n
            if "16" in n and "9" not in n:
                m16_node = n

        if m9_node and m16_node:
            m9_c = sc(read_ac(ws, m9_node, F_28G))
            m16_c = sc(read_ac(ws, m16_node, F_28G))
            if m9_c and m16_c:
                phase_diff = np.degrees(np.angle(m16_c)) - np.degrees(np.angle(m9_c))
                while phase_diff > 180:
                    phase_diff -= 360
                while phase_diff < -180:
                    phase_diff += 360

                result["phase_analysis"] = {
                    "m9_node": m9_node,
                    "m16_node": m16_node,
                    "phase_diff_deg": phase_diff,
                    "differential_active": abs(abs(phase_diff) - 180) < 30,
                }

                print(f"\n>>> Phase Difference (M16 - M9): {phase_diff:.1f}°")
                if abs(abs(phase_diff) - 180) < 30:
                    print("✓✓ DIFFERENTIAL PAIR IS NOW ACTIVE!")
                else:
                    print(f"✗ Still only {phase_diff:.1f}° apart")

    OUT.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"\nResult → {OUT}")
    print("="*70)


if __name__ == "__main__":
    main()
