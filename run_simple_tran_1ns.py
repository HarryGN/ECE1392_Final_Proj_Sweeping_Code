from __future__ import annotations

import json
from pathlib import Path

from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
OUT = ROOT / "simple_tran_1ns_result.json"


def safe_eval(ws, expr: str):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"__error__": str(ex), "__expr__": expr}


def main():
    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()

    # Keep it minimal and robust for this CIW build.
    try:
        ws["evalstring"]("asiChangeAnalysis(asiGetCurrentSession() ?name 'tran ?enable t ?stop \"1n\")")
    except Exception:
        try:
            ws["evalstring"]("asiChangeAnalysis(asiGetCurrentSession() ?name 'tran ?enable t)")
        except Exception:
            pass

    ws["evalstring"]("asiGenerateNetlist(asiGetCurrentSession())")
    try:
        ws["asiNetlist"](sess)
    except Exception:
        pass
    ws["asiRunSimulation"](sess)

    tran_outputs = safe_eval(ws, 'outputs(?map nil ?result "tran")')
    sample_checks = {
        "OUT_PAD_at_1n": safe_eval(ws, 'value(v("/OUT_PAD" ?result "tran") 1n)'),
        "OUT_REP_at_1n": safe_eval(ws, 'value(v("/OUT_REP" ?result "tran") 1n)'),
        "net12_at_1n": safe_eval(ws, 'value(v("/net12" ?result "tran") 1n)'),
    }

    payload = {
        "status": "OK",
        "tran_outputs": tran_outputs,
        "sample_checks": {k: str(v) for k, v in sample_checks.items()},
        "non_nil_summary": {
            "tran_outputs_is_list": isinstance(tran_outputs, list),
            "out_pad_available": not isinstance(sample_checks["OUT_PAD_at_1n"], dict),
            "out_rep_available": not isinstance(sample_checks["OUT_REP_at_1n"], dict),
            "net12_available": not isinstance(sample_checks["net12_at_1n"], dict),
        },
    }

    OUT.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps(payload, indent=2))


if __name__ == "__main__":
    main()
