from __future__ import annotations

import json
from pathlib import Path

from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
OUT = ROOT / "m9_household_check_result.json"
FCHK = 2.8e10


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


def set_var(ws, name: str, value):
    safe_eval(ws, f'asiSetDesignVarVal(asiGetCurrentSession() "{name}" "{value}")')


def run_once(ws, sess):
    safe_eval(ws, "asiGenerateNetlist(asiGetCurrentSession())")
    try:
        ws["asiNetlist"](sess)
    except Exception:
        pass
    ws["asiRunSimulation"](sess)


def find_ctrl_names(ws):
    raw = safe_eval(ws, "asiGetDesignVarList(asiGetCurrentSession())")
    names = set()
    if isinstance(raw, list):
        for p in raw:
            if isinstance(p, (list, tuple)) and len(p) > 0:
                names.add(str(p[0]))
    c0 = "V_CTRL0" if "V_CTRL0" in names else "ctrl0"
    c1 = "V_CTRL1" if "V_CTRL1" in names else "ctrl1"
    return c0, c1, sorted(names)


def read_op_for_m9(ws):
    rec = {}
    for dev in ["/M9<0>", "/M9<1>"]:
        rec[dev] = {
            "region": to_jsonable(safe_eval(ws, f'OP("{dev}" "region")')),
            "vgs": to_jsonable(safe_eval(ws, f'OP("{dev}" "vgs")')),
            "gm": to_jsonable(safe_eval(ws, f'OP("{dev}" "gm")')),
            "id": to_jsonable(safe_eval(ws, f'OP("{dev}" "id")')),
        }
    return rec


def read_ac_gate_values(ws):
    exprs = {
        "M9_0_gate": f'value(v("M9<0>:g" ?result "ac") {FCHK:.6e})',
        "M9_1_gate": f'value(v("M9<1>:g" ?result "ac") {FCHK:.6e})',
        "PORT0_p": f'value(v("PORT0:p" ?result "ac") {FCHK:.6e})',
        "V0_p": f'value(v("V0:p" ?result "ac") {FCHK:.6e})',
        "D_Out": f'value(v("D_Out" ?result "ac") {FCHK:.6e})',
    }
    out = {}
    for k, e in exprs.items():
        out[k] = to_jsonable(safe_eval(ws, e))
    return out


def read_c_ileq_values(ws):
    # 1) Design-variable level values.
    vars_to_check = ["Vin_cap", "Vrep_cap"]
    dvar_values = {}
    for v in vars_to_check:
        dvar_values[v] = to_jsonable(safe_eval(ws, f'asiGetDesignVarVal(asiGetCurrentSession() "{v}")'))

    # 2) Instance OP probes for ILEQ caps (if available in this setup).
    inst_exprs = {
        "I4_0_C1_c": 'OP("/I4<0>/C1" "c")',
        "I4_0_C2_c": 'OP("/I4<0>/C2" "c")',
        "I4_1_C1_c": 'OP("/I4<1>/C1" "c")',
        "I4_1_C2_c": 'OP("/I4<1>/C2" "c")',
        "I4_0_C1_value": 'OP("/I4<0>/C1" "value")',
        "I4_1_C1_value": 'OP("/I4<1>/C1" "value")',
    }
    inst_vals = {k: to_jsonable(safe_eval(ws, e)) for k, e in inst_exprs.items()}

    return {"design_vars": dvar_values, "instance_checks": inst_vals}


def main():
    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()

    # Ensure AC is enabled (CIW build supports minimal signature only).
    safe_eval(ws, "asiChangeAnalysis(asiGetCurrentSession() ?name 'ac ?enable t)")

    c0, c1, all_vars = find_ctrl_names(ws)

    records = {}
    for label, v0, v1 in [("00", "0", "0"), ("11", "0.8", "0.8")]:
        set_var(ws, c0, v0)
        set_var(ws, c1, v1)
        run_once(ws, sess)

        records[label] = {
            "ctrl_assignment": {c0: v0, c1: v1},
            "m9_op": read_op_for_m9(ws),
            "ac_values_28g": read_ac_gate_values(ws),
        }

    cap_info = read_c_ileq_values(ws)

    # Core判据：ctrl=11时 vgs=0 或 gm无提升。
    m9_0_vgs_00 = records["00"]["m9_op"]["/M9<0>"]["vgs"]
    m9_0_vgs_11 = records["11"]["m9_op"]["/M9<0>"]["vgs"]
    m9_0_gm_00 = records["00"]["m9_op"]["/M9<0>"]["gm"]
    m9_0_gm_11 = records["11"]["m9_op"]["/M9<0>"]["gm"]

    def fnum(v):
        try:
            return float(v)
        except Exception:
            return None

    vgs11 = fnum(m9_0_vgs_11)
    gm00 = fnum(m9_0_gm_00)
    gm11 = fnum(m9_0_gm_11)

    gate_control_alarm = False
    reasons = []
    if vgs11 is not None and abs(vgs11) < 1e-6:
        gate_control_alarm = True
        reasons.append("M9<0> vgs at ctrl=11 is ~0")
    if gm00 is not None and gm11 is not None and gm11 <= gm00:
        gate_control_alarm = True
        reasons.append("M9<0> gm does not increase at ctrl=11")

    port_ac = records["11"]["ac_values_28g"].get("PORT0_p")
    gate_ac = records["11"]["ac_values_28g"].get("M9_0_gate")
    ac_disconnect_alarm = False
    try:
        p = complex(str(port_ac).replace(" ", ""))
        g = complex(str(gate_ac).replace(" ", ""))
        if abs(p) > 1e-6 and abs(g) < 1e-9:
            ac_disconnect_alarm = True
    except Exception:
        pass

    payload = {
        "control_vars": [c0, c1],
        "design_vars_visible": all_vars,
        "records": records,
        "c_ileq_value_check": cap_info,
        "judgement": {
            "gate_control_alarm": gate_control_alarm,
            "ac_disconnect_alarm": ac_disconnect_alarm,
            "reasons": reasons,
        },
    }

    OUT.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps(payload, indent=2))


if __name__ == "__main__":
    main()
