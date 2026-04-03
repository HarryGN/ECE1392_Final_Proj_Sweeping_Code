from __future__ import annotations

import json
import numpy as np
from pathlib import Path
from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
OUT = ROOT / "vin_vrep_post_phase_fix_result.json"
F_28G = 2.8e10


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


def read_ac(ws, node: str, f: float):
    v = safe_eval(ws, f'value(v("{node}" ?result "ac") {f:.6e})')
    return None if not is_ok(v) else v


def main():
    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()

    print("\n" + "="*70)
    print("POST-FIX CHECK: Vin_ILEQ and Vrep_ILEQ Phase Relationship")
    print("="*70)

    # Set ctrl=11
    safe_eval(ws, 'asiSetDesignVarVal(asiGetCurrentSession() "V_CTRL0" "0.8")')
    safe_eval(ws, 'asiSetDesignVarVal(asiGetCurrentSession() "V_CTRL1" "0.8")')
    run_ac(ws, sess)

    vin = read_ac(ws, "Vin_ILEQ", F_28G)
    vrep = read_ac(ws, "Vrep_ILEQ", F_28G)

    vin_c = sc(vin)
    vrep_c = sc(vrep)

    result = {}

    if vin_c is not None:
        vin_mag = abs(vin_c)
        vin_phase = np.degrees(np.angle(vin_c))
        result["vin_mag"] = vin_mag
        result["vin_phase_deg"] = vin_phase
        print(f"Vin_ILEQ: {vin_mag:.6f} V @ {vin_phase:.1f}°")
    else:
        print("Vin_ILEQ: UNREADABLE")

    if vrep_c is not None:
        vrep_mag = abs(vrep_c)
        vrep_phase = np.degrees(np.angle(vrep_c))
        result["vrep_mag"] = vrep_mag
        result["vrep_phase_deg"] = vrep_phase
        print(f"Vrep_ILEQ: {vrep_mag:.6f} V @ {vrep_phase:.1f}°")
    else:
        print("Vrep_ILEQ: UNREADABLE")

    if vin_c is not None and vrep_c is not None:
        phase_diff = vrep_phase - vin_phase
        while phase_diff > 180:
            phase_diff -= 360
        while phase_diff < -180:
            phase_diff += 360
        result["phase_diff_deg"] = phase_diff
        print(f"\nPhase Difference (Vrep - Vin): {phase_diff:.1f}°")

        if abs(abs(phase_diff) - 180) < 30:
            print("✓ Vin_ILEQ and Vrep_ILEQ are ANTI-PHASE (180°)")
            result["phase_verdict"] = "ANTI-PHASE (differential enabled)"
        elif abs(phase_diff) < 30:
            print("✗ Vin_ILEQ and Vrep_ILEQ are still IN-PHASE (同相)")
            print("  → Signal NOT reaching ILEQ diff pair correctly!")
            result["phase_verdict"] = "IN-PHASE (still broken)"
        else:
            print(f"? Vin_ILEQ and Vrep_ILEQ at {phase_diff:.1f}° (partial)")
            result["phase_verdict"] = f"PARTIAL ({phase_diff:.1f}°)"

    OUT.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"\nResult → {OUT}")

    print("="*70)


if __name__ == "__main__":
    main()
