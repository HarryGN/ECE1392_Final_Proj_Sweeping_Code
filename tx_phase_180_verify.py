from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
OUT = ROOT / "tx_phase_180_verification_result.json"
F_28G = 2.8e10


def safe_eval(ws, expr: str):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"__error__": str(ex)}


def is_ok(v):
    return not isinstance(v, dict)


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
        "purpose": "TX Phase 180° Verification — Check if phase relationship fixed and peaking achieved",
        "phase_check": {},
        "differential_gain_at_28g": {},
    }

    print("\n" + "="*70)
    print("STEP 1: Verify OUT_PAD and OUT_REP phase relationship (should be 180°)")
    print("="*70)

    # Run AC in ctrl=11 state
    set_var(ws, c0, "0.8")
    set_var(ws, c1, "0.8")
    run_ac(ws, sess)

    # Read OUT_PAD and OUT_REP at 28GHz
    pad_raw = read_ac(ws, "OUT_PAD", F_28G)
    rep_raw = read_ac(ws, "OUT_REP", F_28G)

    pad_c = sc(pad_raw)
    rep_c = sc(rep_raw)

    if pad_c is not None:
        pad_mag = abs(pad_c)
        pad_phase_deg = np.degrees(np.angle(pad_c))
    else:
        pad_mag = None
        pad_phase_deg = None

    if rep_c is not None:
        rep_mag = abs(rep_c)
        rep_phase_deg = np.degrees(np.angle(rep_c))
    else:
        rep_mag = None
        rep_phase_deg = None

    if pad_phase_deg is not None and rep_phase_deg is not None:
        phase_diff_deg = rep_phase_deg - pad_phase_deg
        while phase_diff_deg > 180:
            phase_diff_deg -= 360
        while phase_diff_deg < -180:
            phase_diff_deg += 360
    else:
        phase_diff_deg = None

    result["phase_check"] = {
        "out_pad_mag": pad_mag,
        "out_pad_phase_deg": pad_phase_deg,
        "out_rep_mag": rep_mag,
        "out_rep_phase_deg": rep_phase_deg,
        "phase_diff_deg": phase_diff_deg,
    }

    print(f"OUT_PAD: {pad_mag:.6f} V @ {pad_phase_deg:.1f}°")
    print(f"OUT_REP: {rep_mag:.6f} V @ {rep_phase_deg:.1f}°")
    print(f"Phase Difference: {phase_diff_deg:.1f}° (expected ±180° for diff operation)")

    if phase_diff_deg is not None and abs(abs(phase_diff_deg) - 180) < 30:
        print("✓ Phase is now ANTI-PHASE (180°) — differential operation enabled!")
        phase_check_pass = True
    else:
        print("✗ Phase is NOT 180° — check if modification was applied correctly")
        phase_check_pass = False

    print("\n" + "="*70)
    print("STEP 2: Measure Differential Gain at 28GHz")
    print("="*70)

    # Read D_Out and DB_Out at 28GHz for both ctrl states
    dout_ctrl00 = read_ac(ws, "D_Out", F_28G)
    dbout_ctrl00 = read_ac(ws, "DB_Out", F_28G)

    set_var(ws, c0, "0.8")
    set_var(ws, c1, "0.8")
    run_ac(ws, sess)

    dout_ctrl11 = read_ac(ws, "D_Out", F_28G)
    dbout_ctrl11 = read_ac(ws, "DB_Out", F_28G)

    # Parse complex values
    dout_c00 = sc(dout_ctrl00)
    dbout_c00 = sc(dbout_ctrl00)
    dout_c11 = sc(dout_ctrl11)
    dbout_c11 = sc(dbout_ctrl11)

    # Compute differential gain
    gains = {}
    for ctrl_state, dout_c, dbout_c, label in [
        ("ctrl=00", dout_c00, dbout_c00, "ctrl00"),
        ("ctrl=11", dout_c11, dbout_c11, "ctrl11"),
    ]:
        if dout_c is not None and dbout_c is not None:
            diff_c = dout_c - dbout_c
            diff_mag = abs(diff_c)
            diff_db = 20 * np.log10(diff_mag) if diff_mag > 0 else -np.inf
            port_p = 0.02  # Standard input magnitude
            diff_gain = 20 * np.log10(diff_mag / port_p) if diff_mag > 0 else -np.inf
            gains[label] = {
                "d_out_mag": abs(dout_c),
                "db_out_mag": abs(dbout_c),
                "diff_mag": diff_mag,
                "diff_mag_db": diff_db,
                "diff_gain_db": diff_gain,
            }
            print(f"\n{ctrl_state}:")
            print(f"  D_Out mag:    {abs(dout_c):.6f} V")
            print(f"  DB_Out mag:   {abs(dbout_c):.6f} V")
            print(f"  Differential: {diff_mag:.6f} V ({diff_db:.2f} dB)")
            print(f"  Diff Gain:    {diff_gain:.2f} dB")
        else:
            gains[label] = {"error": "failed to read"}

    result["differential_gain_at_28g"] = gains

    # Peaking check: should see difference between ctrl=00 and ctrl=11
    if "ctrl00" in gains and "ctrl11" in gains:
        g00 = gains["ctrl00"].get("diff_gain_db")
        g11 = gains["ctrl11"].get("diff_gain_db")
        if g00 is not None and g11 is not None and not np.isinf(g00) and not np.isinf(g11):
            peaking = g11 - g00
            print(f"\n>>> Differential Gain Delta (ctrl=11 - ctrl=00): {peaking:.2f} dB")
            if peaking > 3.0:
                print("✓ PEAKING DETECTED! Approximately +4.2 dB expected ✓")
                result["peaking_verdict"] = f"SUCCESS: {peaking:.2f} dB peaking detected!"
            elif peaking > 0.5:
                print(f"◐ Partial peaking: {peaking:.2f} dB (less than expected +4.2 dB)")
                result["peaking_verdict"] = f"PARTIAL: {peaking:.2f} dB"
            else:
                print(f"✗ No significant peaking: {peaking:.2f} dB")
                result["peaking_verdict"] = f"FAILED: {peaking:.2f} dB"
        else:
            result["peaking_verdict"] = "UNREADABLE"
    else:
        result["peaking_verdict"] = "INSUFFICIENT DATA"

    print("\n" + "="*70)
    print("SUMMARY")
    print("="*70)
    print(f"[] Phase Check: {'PASS' if phase_check_pass else 'FAIL'}")
    print(f"[] Peaking: {result.get('peaking_verdict', 'UNKNOWN')}")
    print("="*70)

    OUT.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"\nDetailed results → {OUT}")


if __name__ == "__main__":
    main()
