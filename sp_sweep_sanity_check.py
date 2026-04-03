from __future__ import annotations

import json
from pathlib import Path

from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
OUT = ROOT / "sp_sweep_sanity_check.json"

TRIALS = [
    {"M_MAIN": 8, "M_REP": 1, "R_REP": 500},
    {"M_MAIN": 12, "M_REP": 2, "R_REP": 900},
    {"M_MAIN": 16, "M_REP": 3, "R_REP": 1400},
    {"M_MAIN": 20, "M_REP": 4, "R_REP": 2200},
    {"M_MAIN": 24, "M_REP": 6, "R_REP": 3200},
]

F_START = 1e8
F_STOP = 56e9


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


def get_var(ws, name: str):
    # Read back what ADE currently stores for this design variable.
    return safe_eval(ws, f'asiGetDesignVarVal(asiGetCurrentSession() "{name}")')


def run_trial(ws, sess, trial: dict):
    safe_eval(ws, f'asiSetDesignVarVal(asiGetCurrentSession() "M_MAIN" "{trial["M_MAIN"]}")')
    safe_eval(ws, f'asiSetDesignVarVal(asiGetCurrentSession() "M_REP" "{trial["M_REP"]}")')
    safe_eval(ws, f'asiSetDesignVarVal(asiGetCurrentSession() "R_REP" "{trial["R_REP"]}")')

    rb_m_main = get_var(ws, "M_MAIN")
    rb_m_rep = get_var(ws, "M_REP")
    rb_r_rep = get_var(ws, "R_REP")

    try:
        ws["asiNetlist"](sess)
    except Exception:
        pass
    ws["asiRunSimulation"](sess)

    rl_28 = safe_float(ws, 'db20(mag(value(v("/s11" ?result "sp") 2.8e10)))')
    worst_rl = safe_float(ws, f'ymax(clip(db20(mag(v("/s11" ?result "sp"))) {F_START:.6e} {F_STOP:.6e}))')
    ratio = safe_float(ws, 'abs(average(i("/V1/MINUS" ?result "tran"))/average(i("/V6/MINUS" ?result "tran")))')
    residual = safe_float(ws, 'peakToPeak(v("/OUT_PAD" ?result "tran")-v("/OUT_REP" ?result "tran"))')
    if residual is None:
        residual = safe_float(ws, 'peakToPeak(v("/net1" ?result "tran")-v("/net2" ?result "tran"))')

    return {
        "set": trial,
        "readback": {
            "M_MAIN": None if rb_m_main is None else str(rb_m_main),
            "M_REP": None if rb_m_rep is None else str(rb_m_rep),
            "R_REP": None if rb_r_rep is None else str(rb_r_rep),
        },
        "metrics": {
            "rl28_db": rl_28,
            "worst_rl_db_0p1_to_56g": worst_rl,
            "ratio": ratio,
            "residual": residual,
        },
    }


def main():
    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()

    safe_eval(
        ws,
        "asiChangeAnalysis(asiGetCurrentSession() ?name 'sp ?enable t ?start \"100M\" ?stop \"70G\" ?sweepType 'log ?dec 50)",
    )

    records = []
    for t in TRIALS:
        records.append(run_trial(ws, sess, t))

    unique_readbacks = sorted(
        {
            (
                r["readback"]["M_MAIN"],
                r["readback"]["M_REP"],
                r["readback"]["R_REP"],
            )
            for r in records
        }
    )
    unique_rl28 = sorted({r["metrics"]["rl28_db"] for r in records if r["metrics"]["rl28_db"] is not None})
    unique_worst = sorted(
        {r["metrics"]["worst_rl_db_0p1_to_56g"] for r in records if r["metrics"]["worst_rl_db_0p1_to_56g"] is not None}
    )
    unique_ratio = sorted({r["metrics"]["ratio"] for r in records if r["metrics"]["ratio"] is not None})
    unique_residual = sorted({r["metrics"]["residual"] for r in records if r["metrics"]["residual"] is not None})

    summary = {
        "trials": records,
        "summary": {
            "unique_readback_triplets": unique_readbacks,
            "count_unique_readback_triplets": len(unique_readbacks),
            "unique_rl28_values": unique_rl28,
            "count_unique_rl28_values": len(unique_rl28),
            "unique_worst_rl_values": unique_worst,
            "count_unique_worst_rl_values": len(unique_worst),
            "unique_ratio_values": unique_ratio,
            "count_unique_ratio_values": len(unique_ratio),
            "unique_residual_values": unique_residual,
            "count_unique_residual_values": len(unique_residual),
        },
        "interpretation_hint": "If readbacks change but SP metrics stay identical, variables are likely not connected to SP netlisted path.",
    }

    OUT.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary["summary"], indent=2))
    print(str(OUT))


if __name__ == "__main__":
    main()
