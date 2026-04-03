from __future__ import annotations

import json
from pathlib import Path

from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
OUT = ROOT / "sbd_112g_probe_28g.json"

GOLD_M_MAIN = 64
GOLD_M_MAIN_BTM = 24


def safe_eval(ws, expr: str):
    try:
        return ws["evalstring"](expr)
    except Exception:
        return None


def safe_float(ws, expr: str):
    v = safe_eval(ws, expr)
    if v is None:
        return None
    try:
        return float(v)
    except Exception:
        return None


def set_var(ws, name: str, value):
    safe_eval(ws, f'asiSetDesignVarVal(asiGetCurrentSession() "{name}" "{value}")')


def run_sim(ws, sess):
    safe_eval(ws, "asiGenerateNetlist(asiGetCurrentSession())")
    try:
        ws["asiNetlist"](sess)
    except Exception:
        pass
    ws["asiRunSimulation"](sess)


def main():
    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()

    safe_eval(
        ws,
        "asiChangeAnalysis(asiGetCurrentSession() ?name 'sp ?enable t ?start \"100M\" ?stop \"60G\" ?sweepType 'log ?dec 60)",
    )

    # Probe two points only, as requested.
    points = [
        {"nfin_main": 12, "M_REP": 8, "M_REP_BTM": 4, "Vin_res": "12k", "Vin_cap": "25f", "AVDDL": "0.45"},
        {"nfin_main": 12, "M_REP": 10, "M_REP_BTM": 5, "Vin_res": "8k", "Vin_cap": "20f", "AVDDL": "0.50"},
    ]

    outputs = safe_eval(ws, 'outputs(?map nil ?result "sp")')
    out_list = [str(o) for o in outputs] if isinstance(outputs, list) else []

    expr_candidates = [
        'db20(mag(value(v("/OUT_PAD" ?result "sp") 2.8e10)))-db20(mag(value(v("/OUT_PAD" ?result "sp") 1.0e8)))',
        'db20(mag(value(v("/out" ?result "sp") 2.8e10)))-db20(mag(value(v("/out" ?result "sp") 1.0e8)))',
        'db20(mag(value(v("/net1" ?result "sp") 2.8e10)))-db20(mag(value(v("/net1" ?result "sp") 1.0e8)))',
        'db20(mag(value(v("/s21" ?result "sp") 2.8e10)))-db20(mag(value(v("/s21" ?result "sp") 1.0e8)))',
        'db20(mag(value(v("/s11" ?result "sp") 2.8e10)))-db20(mag(value(v("/s11" ?result "sp") 1.0e8)))',
    ]

    records = []
    for p in points:
        set_var(ws, "M_MAIN", GOLD_M_MAIN)
        set_var(ws, "M_MAIN_BTM", GOLD_M_MAIN_BTM)
        set_var(ws, "Vrep_res", p["Vin_res"])
        set_var(ws, "Vrep_cap", p["Vin_cap"])
        for k, v in p.items():
            set_var(ws, k, v)

        run_sim(ws, sess)

        expr_results = {}
        for e in expr_candidates:
            expr_results[e] = safe_float(ws, e)

        records.append({"point": p, "expr_results": expr_results})

    payload = {
        "sp_outputs": out_list,
        "probe_records": records,
    }
    OUT.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps(payload, indent=2))


if __name__ == "__main__":
    main()
