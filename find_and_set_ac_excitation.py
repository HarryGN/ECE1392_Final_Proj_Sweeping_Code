from __future__ import annotations

import json
from pathlib import Path

from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
OUT = ROOT / "find_and_set_ac_excitation_result.json"


def safe_eval(ws, expr: str):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"__error__": str(ex), "__expr__": expr}


def is_ok(v):
    return not isinstance(v, dict)


def to_jsonable(x):
    if isinstance(x, (str, int, float, bool)) or x is None:
        return x
    if isinstance(x, dict):
        return {str(k): to_jsonable(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [to_jsonable(v) for v in x]
    return str(x)


def run_sim(ws, sess):
    safe_eval(ws, "asiGenerateNetlist(asiGetCurrentSession())")
    try:
        ws["asiNetlist"](sess)
    except Exception:
        pass
    ws["asiRunSimulation"](sess)


def ac_probe(ws):
    exprs = [
        'value(v("PORT0:p" ?result "ac") 2.8e10)',
        'value(v("V0:p" ?result "ac") 2.8e10)',
        'value(v("D_Out" ?result "ac") 2.8e10)',
        'value(v("DB_Out" ?result "ac") 2.8e10)',
    ]
    out = {}
    for e in exprs:
        out[e] = to_jsonable(safe_eval(ws, e))
    return out


def main():
    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()

    # Enable AC in this CIW build.
    safe_eval(ws, "asiChangeAnalysis(asiGetCurrentSession() ?name 'ac ?enable t)")

    run_sim(ws, sess)

    raw_sets = {
        "results": safe_eval(ws, "results()"),
        "outputs_instance": safe_eval(ws, 'outputs(?map nil ?result "instance")'),
        "outputs_primitives": safe_eval(ws, 'outputs(?map nil ?result "primitives")'),
        "outputs_designParamVals": safe_eval(ws, 'outputs(?map nil ?result "designParamVals")'),
        "outputs_variables": safe_eval(ws, 'outputs(?map nil ?result "variables")'),
        "outputs_model": safe_eval(ws, 'outputs(?map nil ?result "model")'),
    }

    before_ac = ac_probe(ws)

    # Try common ways to force AC excitation on likely source instances.
    attempts = []
    cmds = [
        # Try direct source instance param pokes via calculator functions.
        'desVar("ACMAG" "1")',
        'desVar("acmag" "1")',
        'desVar("VAC" "1")',
        'desVar("vin_ac" "1")',
        # Try setting instance params through ADE if supported.
        'asiSetInstParamVal(asiGetCurrentSession() "V0" "acmag" "1")',
        'asiSetInstParamVal(asiGetCurrentSession() "V0" "mag" "1")',
        'asiSetInstParamVal(asiGetCurrentSession() "PORT0" "mag" "1")',
        'asiSetInstParamVal(asiGetCurrentSession() "PORT0" "acmag" "1")',
        'asiSetInstParamValue(asiGetCurrentSession() "V0" "acmag" "1")',
        'asiSetInstParamValue(asiGetCurrentSession() "PORT0" "mag" "1")',
        # Save all just in case and rerun.
        'save(\'all)',
    ]

    for c in cmds:
        r = safe_eval(ws, c)
        attempts.append({"cmd": c, "ok": is_ok(r), "ret": to_jsonable(r)})

    run_sim(ws, sess)
    after_ac = ac_probe(ws)

    payload = {
        "result_sets": to_jsonable(raw_sets),
        "ac_probe_before": before_ac,
        "ac_set_attempts": attempts,
        "ac_probe_after": after_ac,
    }

    OUT.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps(payload, indent=2))


if __name__ == "__main__":
    main()
