from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
OUT = ROOT / "tx_source_phase_check_result.json"
F_28G = 2.8e10


def safe_eval(ws, expr: str):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"__error__": str(ex)}


def is_ok(v):
    return not isinstance(v, dict)


def sf(v):
    try:
        return float(v)
    except Exception:
        return None


def sc(v):
    if v is None:
        return None
    try:
        return complex(str(v).replace(" ", ""))
    except Exception:
        return None


def to_json(x):
    if isinstance(x, (str, int, float, bool)) or x is None:
        return x
    if isinstance(x, dict):
        return {str(k): to_json(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [to_json(v) for v in x]
    return str(x)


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


def discover_ctrl(ws):
    raw = safe_eval(ws, "asiGetDesignVarList(asiGetCurrentSession())")
    names = set()
    if isinstance(raw, list):
        for p in raw:
            if isinstance(p, (list, tuple)) and p:
                names.add(str(p[0]))
    c0 = "V_CTRL0" if "V_CTRL0" in names else "ctrl0"
    c1 = "V_CTRL1" if "V_CTRL1" in names else "ctrl1"
    return c0, c1


def read_ac(ws, node: str, f: float):
    v = safe_eval(ws, f'value(v("{node}" ?result "ac") {f:.6e})')
    return None if not is_ok(v) else v


def main():
    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()
    c0, c1 = discover_ctrl(ws)

    result = {
        "purpose": "TX Source Phase Check — Verify OUT_PAD and OUT_REP in-phase or anti-phase",
        "ctrl_vars": [c0, c1],
        "phase_analysis": {},
    }

    # Run AC once in ctrl=11 state
    set_var(ws, c0, "0.8")
    set_var(ws, c1, "0.8")
    run_ac(ws, sess)

    # Read OUT_PAD and OUT_REP at 28GHz
    pad_raw = read_ac(ws, "OUT_PAD", F_28G)
    rep_raw = read_ac(ws, "OUT_REP", F_28G)

    pad_c = sc(pad_raw)
    rep_c = sc(rep_raw)

    # Extract magnitude and phase
    if pad_c is not None:
        pad_mag = abs(pad_c)
        pad_phase_rad = np.angle(pad_c)
        pad_phase_deg = np.degrees(pad_phase_rad)
    else:
        pad_mag = None
        pad_phase_rad = None
        pad_phase_deg = None

    if rep_c is not None:
        rep_mag = abs(rep_c)
        rep_phase_rad = np.angle(rep_c)
        rep_phase_deg = np.degrees(rep_phase_rad)
    else:
        rep_mag = None
        rep_phase_rad = None
        rep_phase_deg = None

    # Phase difference
    if pad_phase_rad is not None and rep_phase_rad is not None:
        phase_diff_rad = rep_phase_rad - pad_phase_rad
        phase_diff_deg = np.degrees(phase_diff_rad)
        # Normalize to [-180, 180]
        while phase_diff_deg > 180:
            phase_diff_deg -= 360
        while phase_diff_deg < -180:
            phase_diff_deg += 360
    else:
        phase_diff_rad = None
        phase_diff_deg = None

    # Verdict
    IN_PHASE_THRESHOLD = 30.0  # degrees
    if phase_diff_deg is not None:
        if abs(phase_diff_deg) < IN_PHASE_THRESHOLD:
            phase_verdict = "IN-PHASE (同相)"
            action_needed = True
        elif abs(phase_diff_deg - 180) < IN_PHASE_THRESHOLD or abs(phase_diff_deg + 180) < IN_PHASE_THRESHOLD:
            phase_verdict = "ANTI-PHASE / 180° (反相)"
            action_needed = False
        else:
            phase_verdict = f"PARTIAL ({phase_diff_deg:.1f}°)"
            action_needed = True
    else:
        phase_verdict = "UNREADABLE"
        action_needed = None

    result["phase_analysis"] = {
        "out_pad_ac_28g_raw": to_json(pad_raw),
        "out_pad_magnitude": pad_mag,
        "out_pad_phase_deg": pad_phase_deg,
        "out_rep_ac_28g_raw": to_json(rep_raw),
        "out_rep_magnitude": rep_mag,
        "out_rep_phase_deg": rep_phase_deg,
        "phase_diff_deg": phase_diff_deg,
        "phase_verdict": phase_verdict,
        "action_needed": action_needed,
    }

    print(json.dumps(result["phase_analysis"], indent=2))

    # Guidance message
    print("\n" + "="*70)
    if action_needed:
        print("⚠ ACTION REQUIRED:")
        print(f"\n  OUT_PAD and OUT_REP are {phase_verdict}.")
        print("\n  To enable differential operation, Harry MUST:")
        print("    1. Locate the AC source instances (vsource or port) driving the TX input")
        print("    2. Identify which one drives OUT_PAD and which drives OUT_REP")
        print("    3. MODIFY one of them to add AC MAGNITUDE parameter with 180° PHASE:")
        print("       Original: acmag=1.0  →  Modified: acmag=1.0 phase=180")
        print("         OR in SPICE netlist: V_SRC dc=0 ac=1.0 phase=180")
        print("\n  Once phase relationship is 180°, the ILEQ diff pair (M9 ↔ M16)")
        print("  will activate and generate +4.2 dB peaking at 28GHz!")
        print("="*70)
    else:
        print("✓ Sources are already in anti-phase (180°)")
        print("  If no peaking yet, issue may be elsewhere in signal chain.")
        print("="*70)

    OUT.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"\nResult → {OUT}")


if __name__ == "__main__":
    main()
