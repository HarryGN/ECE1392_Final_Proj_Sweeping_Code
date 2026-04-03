"""AC Gate Trace — 暴露 M9 栅极节点并追踪 AC 信号

三层探针:
  Layer 0 : DC tran 末值 — 直接读 M9<0>:g (tran 已保存), 无需新保存
  Layer 1 : 尝试强制在 AC 中保存栅极节点, 重跑 AC, 读尝试列表
  Layer 2 : 汇报判据
    • 如果 ctrl=11 AC 幅值 == 0 → 连线未通 / 开关阻抗无穷
    • 如果 ctrl=11 AC 幅值小但增益差 == 0 dB → C_ILEQ 电容不足
"""
from __future__ import annotations

import json
from pathlib import Path

from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
OUT = ROOT / "ac_gate_trace_result.json"
F_28G = 2.8e10


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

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
    """True when skillbridge returned a non-error result."""
    return not isinstance(v, dict)


def set_var(ws, name: str, value: str):
    safe_eval(ws, f'asiSetDesignVarVal(asiGetCurrentSession() "{name}" "{value}")')


def run_sim(ws, sess, analysis: str = "ac"):
    """Enable requested analysis, regenerate netlist, run."""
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


# ---------------------------------------------------------------------------
# Layer 0 : DC gate voltage from tran (M9<0>:g already in tran saves)
# ---------------------------------------------------------------------------

_TRAN_GATE_CANDIDATES = [
    "M9<0>:g", "M9\\<0\\>:g",
    "net3<0>", "net3\\<0\\>",
    "net3<1>", "net3\\<1\\>",
]


def dc_gate_from_tran(ws) -> dict:
    """Read final transient value at M9 gate nodes."""
    rec: dict = {}
    for node in _TRAN_GATE_CANDIDATES:
        # finalValue is safer than value(x, t) when tran stop changes
        v_final = safe_eval(ws, f'finalValue(v("{node}" ?result "tran"))')
        v_1ns   = safe_eval(ws, f'value(v("{node}" ?result "tran") 1e-9)')
        if is_ok(v_final) or is_ok(v_1ns):
            rec[node] = {"final": to_jsonable(v_final), "at_1ns": to_jsonable(v_1ns)}
    return rec


# ---------------------------------------------------------------------------
# Layer 1a : Force-save gate nodes for AC (multiple approaches)
# ---------------------------------------------------------------------------

_SAVE_ATTEMPTS = [
    # Spectre-style "save" command via evalstring
    r'save v("M9<0>:g")',
    r'save v("net3<0>")',
    r'save v("net3<1>")',
    # Virtuoso ADE SKILL — add output expression
    r'asiAddOutputExpr(asiGetCurrentSession() ?exprSetName "gate_probe" ?name "M9_gate_0" ?expr {v("M9<0>:g")} ?result "ac")',
    r'asiAddOutputExpr(asiGetCurrentSession() ?exprSetName "gate_probe" ?name "net3_0" ?expr {v("net3<0>")} ?result "ac")',
    r'asiAddOutputExpr(asiGetCurrentSession() ?exprSetName "gate_probe" ?name "net3_1" ?expr {v("net3<1>")} ?result "ac")',
    # ADE save-alias forms
    r'asiAddSaveOp(asiGetCurrentSession() "voltage" "M9<0>:g")',
    r'asiAddSaveOp(asiGetCurrentSession() "voltage" "net3<0>")',
    r'asiAddSaveOp(asiGetCurrentSession() "voltage" "net3<1>")',
    # Simulator-level options
    r'asiSetSimOption(asiGetCurrentSession() "save" "allpub")',
    r'asiAddOption(asiGetCurrentSession() "save" "allpub")',
    r'asiSetAnalysisParam(asiGetCurrentSession() "ac" "save" "allpub")',
    # Try setting simulator save option directly
    r'simulator("spectre") results("spectre") options(save "allpub")',
    r'asiSetEnvOption(asiGetCurrentSession() ?name "save" ?value "allpub")',
    # Append to existing save list via netlist option
    r'saveOption(?save "allpub")',
]


def try_force_saves(ws) -> list[dict]:
    results = []
    for cmd in _SAVE_ATTEMPTS:
        ret = safe_eval(ws, cmd)
        results.append({"cmd": cmd, "ok": is_ok(ret), "ret": to_jsonable(ret)})
    return results


# ---------------------------------------------------------------------------
# Layer 1b : Read AC gate voltage — try many node name variants
# ---------------------------------------------------------------------------

_AC_GATE_NODES = [
    "M9<0>:g", "M9\\<0\\>:g",
    "net3<0>", "net3\\<0\\>",
    "net3<1>", "net3\\<1\\>",
    "M9<1>:g", "M9\\<1\\>:g",
    "CILEQ<0>", "CILEQ\\<0\\>",
    "CILEQ<1>", "CILEQ\\<1\\>",
]


def read_ac_at_28g(ws) -> dict:
    rec = {}
    # Also read D_Out and PORT0 as sanity references
    for ref in ["D_Out", "DB_Out", "PORT0:p"]:
        v = safe_eval(ws, f'value(v("{ref}" ?result "ac") {F_28G:.6e})')
        if is_ok(v):
            rec[ref] = to_jsonable(v)
        else:
            rec[ref] = None

    for node in _AC_GATE_NODES:
        v = safe_eval(ws, f'value(v("{node}" ?result "ac") {F_28G:.6e})')
        rec[node] = to_jsonable(v) if is_ok(v) else None
    return rec


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()
    c0, c1 = discover_ctrl(ws)

    # Snapshot current AC output list before any changes
    ac_outputs_before = to_jsonable(
        safe_eval(ws, 'outputs(?map nil ?result "ac")')
    )
    tran_outputs_sample = to_jsonable(
        safe_eval(ws, 'outputs(?map nil ?result "tran")')
    )

    results = {
        "ctrl_vars": [c0, c1],
        "ac_outputs_before": ac_outputs_before,
        "tran_outputs_sample": tran_outputs_sample,
        "save_attempts": [],
        "ctrl_states": {},
        "verdict": {},
    }

    # Attempt to force-save gate nodes ONCE before we start sweeping
    results["save_attempts"] = try_force_saves(ws)

    # Now sweep ctrl=00 and ctrl=11
    for label, v0, v1 in [("00", "0", "0"), ("11", "0.8", "0.8")]:
        set_var(ws, c0, v0)
        set_var(ws, c1, v1)

        # --- Layer 0: tran DC (enable tran + ac together) ---
        run_sim(ws, sess, "tran")
        dc_gate = dc_gate_from_tran(ws)

        # --- Layer 1: AC ---
        run_sim(ws, sess, "ac")
        ac_gate = read_ac_at_28g(ws)

        # AC of D_Out (the verified working node)
        d_out_ac_db = safe_eval(
            ws,
            f'db20(mag(value(v("D_Out" ?result "ac") {F_28G:.6e})))'
        )

        results["ctrl_states"][label] = {
            "ctrl_assignment": {c0: v0, c1: v1},
            "dc_gate_from_tran": dc_gate,
            "ac_gate_28g": ac_gate,
            "d_out_ac_db_28g": to_jsonable(d_out_ac_db),
        }

    # ------------------------------------------------------------------
    # Verdict logic
    # ------------------------------------------------------------------
    s00 = results["ctrl_states"].get("00", {})
    s11 = results["ctrl_states"].get("11", {})

    # Gate DC delta (from tran)
    def best_dc(state: dict) -> float | None:
        for node in ["M9<0>:g", "M9\\<0\\>:g", "net3<0>", "net3\\<0\\>"]:
            entry = state.get("dc_gate_from_tran", {}).get(node)
            if entry:
                v = entry.get("final") or entry.get("at_1ns")
                try:
                    return float(str(v).split("(")[0])
                except Exception:
                    try:
                        return float(v)
                    except Exception:
                        pass
        return None

    dc_00 = best_dc(s00)
    dc_11 = best_dc(s11)
    dc_delta = None if (dc_00 is None or dc_11 is None) else abs(dc_11 - dc_00)

    # Gate AC magnitude at 28 GHz
    def best_ac_mag(state: dict) -> float | None:
        ag = state.get("ac_gate_28g", {})
        for node in ["M9<0>:g", "M9\\<0\\>:g", "net3<0>", "net3\\<0\\>"]:
            v = ag.get(node)
            if v is not None:
                try:
                    return abs(complex(str(v).replace(" ", "")))
                except Exception:
                    pass
        return None

    ac_mag_00 = best_ac_mag(s00)
    ac_mag_11 = best_ac_mag(s11)

    # D_Out gain delta
    def safe_float(v):
        try:
            return float(v)
        except Exception:
            return None

    g_00 = safe_float(s00.get("d_out_ac_db_28g"))
    g_11 = safe_float(s11.get("d_out_ac_db_28g"))
    gain_delta_db = None if (g_00 is None or g_11 is None) else (g_11 - g_00)

    # --- Classification ---
    if dc_delta is not None:
        if dc_delta < 1e-4:
            dc_verdict = "FAIL: M9 gate DC voltage does NOT change with ctrl (Δ < 0.1mV) → control path is BROKEN"
        else:
            dc_verdict = f"OK: M9 gate DC shifts by {dc_delta*1e3:.2f} mV between ctrl=00 and ctrl=11"
    else:
        dc_verdict = "UNKNOWN: Could not read M9 gate DC voltage from tran"

    if ac_mag_00 is None and ac_mag_11 is None:
        ac_verdict = "UNKNOWN: M9 gate node still not in AC outputs — save attempt may have failed"
    elif ac_mag_11 is not None and ac_mag_11 < 1e-9:
        ac_verdict = "CRITERION 1 HIT: AC magnitude at M9 gate is 0 at ctrl=11 → wiring not connected OR switch impedance = ∞"
    elif ac_mag_11 is not None and ac_mag_11 > 1e-9 and gain_delta_db is not None and abs(gain_delta_db) < 0.1:
        ac_verdict = (
            f"CRITERION 2 HIT: M9 gate HAS AC signal ({ac_mag_11:.3e} V) but D_Out gain delta = {gain_delta_db:.2f} dB "
            "→ C_ILEQ capacitor (Vin_cap/Vrep_cap) is too small, must be increased!"
        )
    elif ac_mag_11 is not None and gain_delta_db is not None and abs(gain_delta_db) > 0.5:
        ac_verdict = (
            f"PASS: gate AC = {ac_mag_11:.3e} V, D_Out gain delta = {gain_delta_db:.2f} dB at 28 GHz"
        )
    else:
        ac_verdict = (
            f"PARTIAL: gate_00={ac_mag_00}, gate_11={ac_mag_11}, gain_delta={gain_delta_db}"
        )

    results["verdict"] = {
        "dc_gate_00_V": dc_00,
        "dc_gate_11_V": dc_11,
        "dc_gate_delta_mV": None if dc_delta is None else dc_delta * 1e3,
        "ac_gate_mag_00": ac_mag_00,
        "ac_gate_mag_11": ac_mag_11,
        "d_out_gain_00_db": g_00,
        "d_out_gain_11_db": g_11,
        "gain_delta_db": gain_delta_db,
        "dc_verdict": dc_verdict,
        "ac_verdict": ac_verdict,
        "summary": f"DC: {dc_verdict} | AC: {ac_verdict}",
    }

    print(json.dumps(results["verdict"], indent=2))

    OUT.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"\nFull results saved → {OUT}")


if __name__ == "__main__":
    main()
