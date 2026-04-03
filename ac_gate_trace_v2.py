"""AC Gate Trace v2 — 修正节点名双反斜杠编码

关键修复:
  • SKILL 字符串 "M9\\<0\\>:g" (双反斜杠) → SKILL 解释为 M9\<0\>:g ← 与 outputs() 列表匹配
  • 单反斜杠 "M9\<0\>:g" → SKILL 将 \< 视为无效转义并剥离 → 成为 M9<0>:g ← 找不到

新增探针:
  • ctrl_bus\\<0\\>  / ctrl_bus\\<1\\>  — ILEQ 控制总线节点 (已在 outputs 列表中)
  • I4\\<0\\>.M0:g  / I4\\<1\\>.M0:g  — ILEQ 内部开关晶体管栅极 (已在 outputs 列表中)
  • M16\\<0\\>:g    / M16\\<1\\>:g    — M16 栅极 (隔离开关)
"""
from __future__ import annotations

import json
from pathlib import Path

from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
OUT  = ROOT / "ac_gate_trace_v2_result.json"
F_28G = 2.8e10

# ── helpers ──────────────────────────────────────────────────────────────────

def safe_eval(ws, expr: str):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"__error__": str(ex), "__expr__": expr}


def to_jsonable(x):
    if isinstance(x, (str, int, float, bool)) or x is None:
        return x
    if isinstance(x, dict):
        return {str(k): to_jsonable(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [to_jsonable(v) for v in x]
    return str(x)


def is_ok(v):
    return not isinstance(v, dict)


def set_var(ws, name: str, value: str):
    safe_eval(ws, f'asiSetDesignVarVal(asiGetCurrentSession() "{name}" "{value}")')


def run_sim(ws, sess, analysis: str):
    safe_eval(ws, f"asiChangeAnalysis(asiGetCurrentSession() ?name '{analysis} ?enable t)")
    safe_eval(ws, "asiGenerateNetlist(asiGetCurrentSession())")
    try:
        ws["asiNetlist"](sess)
    except Exception:
        pass
    ws["asiRunSimulation"](sess)


def discover_ctrl(ws):
    raw = safe_eval(ws, "asiGetDesignVarList(asiGetCurrentSession())")
    names: set[str] = set()
    if isinstance(raw, list):
        for p in raw:
            if isinstance(p, (list, tuple)) and p:
                names.add(str(p[0]))
    c0 = "V_CTRL0" if "V_CTRL0" in names else "ctrl0"
    c1 = "V_CTRL1" if "V_CTRL1" in names else "ctrl1"
    return c0, c1


# ── SKILL-safe node names (double-backslash in Python raw strings) ────────────
#
#   Python raw string r"M9\\<0\\>:g"  =  Python string  M9\\<0\\>:g
#   When placed in an evalstring:
#     value(v("M9\\<0\\>:g" ...) ...)
#   SKILL string literal "M9\\<0\\>:g" → SKILL string value = M9\<0\>:g  ← MATCHES stored name
#
# ─────────────────────────────────────────────────────────────────────────────

# (skill_query_name, label_in_result)
PROBE_NODES = [
    # M9 gate (primary target)
    (r"M9\\<0\\>:g",          "M9_0_gate"),
    (r"M9\\<1\\>:g",          "M9_1_gate"),
    # M16 gate (ILEQ isolation switch)
    (r"M16\\<0\\>:g",         "M16_0_gate"),
    (r"M16\\<1\\>:g",         "M16_1_gate"),
    # ILEQ subckt internal switch gate
    (r"I4\\<0\\>.M0:g",       "I4_0_M0_gate"),
    (r"I4\\<1\\>.M0:g",       "I4_1_M0_gate"),
    # ctrl_bus node (direct control bus in top-level schematic)
    (r"ctrl_bus\\<0\\>",      "ctrl_bus_0"),
    (r"ctrl_bus\\<1\\>",      "ctrl_bus_1"),
    # Reference / sanity
    ("D_Out",                  "D_Out"),
    ("DB_Out",                 "DB_Out"),
    ("PORT0:p",                "PORT0"),
]


def probe_all(ws, result: str, freq: float | None = None) -> dict:
    """Read all probe nodes from a given result set.
    
    For 'ac': returns complex value at `freq`.
    For 'tran': returns scalar value at t=1ns.
    """
    out = {}
    for skill_name, label in PROBE_NODES:
        if result == "ac" and freq is not None:
            expr = f'value(v("{skill_name}" ?result "ac") {freq:.6e})'
        else:
            expr = f'value(v("{skill_name}" ?result "tran") 1e-9)'
        val = safe_eval(ws, expr)
        out[label] = to_jsonable(val) if is_ok(val) else None
    return out


# ── main ─────────────────────────────────────────────────────────────────────

def main():
    ws   = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()
    c0, c1 = discover_ctrl(ws)

    results = {
        "ctrl_vars": [c0, c1],
        "ctrl_states": {},
        "verdict": {},
    }

    for label, v0, v1 in [("00", "0", "0"), ("11", "0.8", "0.8")]:
        set_var(ws, c0, v0)
        set_var(ws, c1, v1)

        # — Tran (DC gate voltage) —
        run_sim(ws, sess, "tran")
        tran_vals = probe_all(ws, "tran")

        # — AC (gate AC magnitude) —
        run_sim(ws, sess, "ac")
        ac_vals = probe_all(ws, "ac", freq=F_28G)

        # D_Out gain in dB
        d_out_db = to_jsonable(safe_eval(
            ws, f'db20(mag(value(v("D_Out" ?result "ac") {F_28G:.6e})))'
        ))

        results["ctrl_states"][label] = {
            "ctrl": {c0: v0, c1: v1},
            "tran_gate_dc_1ns": tran_vals,
            "ac_28g": ac_vals,
            "d_out_ac_db_28g": d_out_db,
        }

    # ── verdict ──────────────────────────────────────────────────────────────
    s00 = results["ctrl_states"].get("00", {})
    s11 = results["ctrl_states"].get("11", {})

    def safe_float(v):
        try: return float(v)
        except Exception: return None

    def safe_complex_mag(v):
        if v is None: return None
        try: return abs(complex(str(v).replace(" ", "")))
        except Exception: return None

    # DC gate delta (from tran at 1ns)
    dc_gate_00 = safe_float(s00.get("tran_gate_dc_1ns", {}).get("M9_0_gate"))
    dc_gate_11 = safe_float(s11.get("tran_gate_dc_1ns", {}).get("M9_0_gate"))
    ctrl_bus_00 = safe_float(s00.get("tran_gate_dc_1ns", {}).get("ctrl_bus_0"))
    ctrl_bus_11 = safe_float(s11.get("tran_gate_dc_1ns", {}).get("ctrl_bus_0"))

    dc_gate_delta  = None if (dc_gate_00  is None or dc_gate_11  is None) else abs(dc_gate_11  - dc_gate_00)
    ctrl_bus_delta = None if (ctrl_bus_00 is None or ctrl_bus_11 is None) else abs(ctrl_bus_11 - ctrl_bus_00)

    # AC gate magnitude
    ac_gate_mag_00 = safe_complex_mag(s00.get("ac_28g", {}).get("M9_0_gate"))
    ac_gate_mag_11 = safe_complex_mag(s11.get("ac_28g", {}).get("M9_0_gate"))
    ac_ctrl_bus_00 = safe_complex_mag(s00.get("ac_28g", {}).get("ctrl_bus_0"))
    ac_ctrl_bus_11 = safe_complex_mag(s11.get("ac_28g", {}).get("ctrl_bus_0"))

    # D_Out gain delta
    g00 = safe_float(s00.get("d_out_ac_db_28g"))
    g11 = safe_float(s11.get("d_out_ac_db_28g"))
    gain_delta = None if (g00 is None or g11 is None) else (g11 - g00)

    # Build verdict lines
    lines = []

    # ctrl_bus check
    if ctrl_bus_delta is not None:
        if ctrl_bus_delta < 1e-4:
            lines.append(f"[ctrl_bus DC] FAIL: ctrl_bus<0> does NOT change (Δ={ctrl_bus_delta*1e3:.3f} mV) → V_CTRL is NOT reaching any gate")
        else:
            lines.append(f"[ctrl_bus DC] OK: ctrl_bus<0> shifts {ctrl_bus_delta*1e3:.2f} mV (00={ctrl_bus_00:.4f}V vs 11={ctrl_bus_11:.4f}V)")
    else:
        lines.append("[ctrl_bus DC] UNKNOWN: ctrl_bus<0> node not readable from tran")

    # Gate DC check
    if dc_gate_delta is not None:
        if dc_gate_delta < 1e-4:
            lines.append(f"[M9 gate DC] FAIL: M9<0> gate DC does NOT change (Δ={dc_gate_delta*1e3:.3f} mV)")
        else:
            lines.append(f"[M9 gate DC] SHIFT: M9<0> gate DC shifts {dc_gate_delta*1e3:.2f} mV")
    else:
        lines.append("[M9 gate DC] UNKNOWN: M9<0>:g still not readable — node name mismatch")

    # AC gate criterion
    if ac_gate_mag_11 is not None:
        if ac_gate_mag_11 < 1e-9:
            lines.append(
                "★ CRITERION 1: AC magnitude at M9<0> gate = 0 at ctrl=11 "
                "→ 连线未通 or 开关阻抗无穷大 (switch path broken)"
            )
        elif gain_delta is not None and abs(gain_delta) < 0.1:
            lines.append(
                f"★ CRITERION 2: M9 gate AC = {ac_gate_mag_11:.3e} V (NOT zero) but gain delta = {gain_delta:.2f} dB "
                "→ C_ILEQ (Vin_cap/Vrep_cap) 太小, 需要增大!"
            )
        else:
            lines.append(
                f"★ PASS: gate AC = {ac_gate_mag_11:.3e} V, gain delta = {gain_delta} dB at 28GHz"
            )
    else:
        lines.append("[M9 gate AC] UNKNOWN: Could not read M9<0>:g from AC results")

    # I4 internal switch gate
    i4_0_00 = safe_float(s00.get("tran_gate_dc_1ns", {}).get("I4_0_M0_gate"))
    i4_0_11 = safe_float(s11.get("tran_gate_dc_1ns", {}).get("I4_0_M0_gate"))
    if i4_0_00 is not None and i4_0_11 is not None:
        delta = abs(i4_0_11 - i4_0_00)
        if delta > 1e-4:
            lines.append(f"[I4<0>.M0 gate DC] SHIFTS {delta*1e3:.2f} mV → ILEQ switch IS being toggled")
        else:
            lines.append(f"[I4<0>.M0 gate DC] NO CHANGE (Δ={delta*1e6:.1f} µV) → switch NOT toggled")

    results["verdict"] = {
        "dc_gate_00_V":       dc_gate_00,
        "dc_gate_11_V":       dc_gate_11,
        "dc_gate_delta_mV":   None if dc_gate_delta  is None else dc_gate_delta  * 1e3,
        "ctrl_bus_00_V":      ctrl_bus_00,
        "ctrl_bus_11_V":      ctrl_bus_11,
        "ctrl_bus_delta_mV":  None if ctrl_bus_delta is None else ctrl_bus_delta * 1e3,
        "ac_gate_mag_00":     ac_gate_mag_00,
        "ac_gate_mag_11":     ac_gate_mag_11,
        "ac_ctrl_bus_mag_00": ac_ctrl_bus_00,
        "ac_ctrl_bus_mag_11": ac_ctrl_bus_11,
        "d_out_gain_00_db":   g00,
        "d_out_gain_11_db":   g11,
        "gain_delta_db":      gain_delta,
        "verdict_lines":      lines,
    }

    print("\n=== AC Gate Trace v2 Verdict ===")
    for line in lines:
        print(" ", line)
    print(f"\n  D_Out gain: ctrl=00 → {g00} dB, ctrl=11 → {g11} dB, delta = {gain_delta} dB")

    OUT.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"\nFull results → {OUT}")


if __name__ == "__main__":
    main()
