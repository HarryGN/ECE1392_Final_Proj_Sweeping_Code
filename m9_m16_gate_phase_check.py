from __future__ import annotations

import json
import numpy as np
from pathlib import Path
from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
OUT = ROOT / "m9_m16_gate_phase_check.json"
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
    print("M9:g and M16:g Gate Phase Check (Direct Diff Pair Gates)")
    print("="*70)

    # Set ctrl=11
    safe_eval(ws, 'asiSetDesignVarVal(asiGetCurrentSession() "V_CTRL0" "0.8")')
    safe_eval(ws, 'asiSetDesignVarVal(asiGetCurrentSession() "V_CTRL1" "0.8")')
    run_ac(ws, sess)

    m9_g = read_ac(ws, "M9:g", F_28G)
    m16_g = read_ac(ws, "M16:g", F_28G)

    m9_c = sc(m9_g)
    m16_c = sc(m16_g)

    result = {}

    if m9_c is not None:
        m9_mag = abs(m9_c)
        m9_phase = np.degrees(np.angle(m9_c))
        result["m9_g_mag"] = m9_mag
        result["m9_g_phase_deg"] = m9_phase
        print(f"M9:g  @ 28GHz: {m9_mag:.6f} V @ {m9_phase:.1f}°")
    else:
        print(f"M9:g  @ 28GHz: UNREADABLE")

    if m16_c is not None:
        m16_mag = abs(m16_c)
        m16_phase = np.degrees(np.angle(m16_c))
        result["m16_g_mag"] = m16_mag
        result["m16_g_phase_deg"] = m16_phase
        print(f"M16:g @ 28GHz: {m16_mag:.6f} V @ {m16_phase:.1f}°")
    else:
        print(f"M16:g @ 28GHz: UNREADABLE")

    if m9_c is not None and m16_c is not None:
        phase_diff = m16_phase - m9_phase
        while phase_diff > 180:
            phase_diff -= 360
        while phase_diff < -180:
            phase_diff += 360
        result["gate_phase_diff_deg"] = phase_diff

        print(f"\nPhase Difference (M16:g - M9:g): {phase_diff:.1f}°")

        # Cross-coupled check
        if m9_mag > 1e-6 and m16_mag > 1e-6:
            if abs(abs(phase_diff) - 180) < 30:
                print("✓✓ EXCELLENT! M9 and M16 gates are ANTI-PHASE (180°)")
                print("   → Cross-coupled pair ACTIVE → +4.2dB peaking should appear!")
                result["outcome"] = "DIFFERENTIAL PAIR ACTIVATED"
            elif abs(phase_diff) < 30:
                print("✗ M9 and M16 gates are still IN-PHASE")
                print("  → Even though sources now 180°, gates still same phase")
                result["outcome"] = "GATES STILL IN-PHASE (signal routing broken)"
            else:
                print(f"? Partial anti-phase: {phase_diff:.1f}°")
                result["outcome"] = f"PARTIAL ({phase_diff:.1f}°)"
        else:
            print(f"⚠ Gates have very low AC signal: M9={m9_mag:.2e}, M16={m16_mag:.2e}")
            result["outcome"] = "GATES BARELY DRIVEN"

    OUT.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"\nResult → {OUT}")
    print("="*70)


if __name__ == "__main__":
    main()
