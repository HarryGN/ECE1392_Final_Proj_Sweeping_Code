from __future__ import annotations

import itertools
import json
from pathlib import Path

from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
OUT = ROOT / "sbd_112g_two_phase_result.json"

# Use fixed golden-set sizing for main path as requested.
GOLD_M_MAIN = 64
GOLD_M_MAIN_BTM = 24

INIT_VARS = {
    "AVDDL": "0.45",
    "ctrl0": "0.8",
    "ctrl1": "0.8",
    "Vin_res": "12k",
    "Vrep_res": "12k",
    "Vin_cap": "25f",
    "Vrep_cap": "25f",
    "nfin_main": "12",
    "nfin_ileq": "6",
    "nfin_latch_n": "8",
    "nfin_latch_p": "12",
    "td_clk": "17.85p",
    "M_MAIN": str(GOLD_M_MAIN),
    "M_MAIN_BTM": str(GOLD_M_MAIN_BTM),
}

PHASE1_NFIN_MAIN = [8, 10, 12, 14, 16]
PHASE1_M_REP = [4, 6, 8, 10]
PHASE1_M_REP_BTM = [2, 3, 4, 5]

PHASE2_RES = ["8k", "10k", "12k", "14k", "16k"]
PHASE2_CAP = ["15f", "20f", "25f", "30f", "35f"]
PHASE2_AVDDL = ["0.40", "0.45", "0.50"]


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


def set_var(ws, name: str, value: str | int | float):
    safe_eval(ws, f'asiSetDesignVarVal(asiGetCurrentSession() "{name}" "{value}")')


def run_sim(ws, sess):
    safe_eval(ws, "asiGenerateNetlist(asiGetCurrentSession())")
    try:
        ws["asiNetlist"](sess)
    except Exception:
        pass
    ws["asiRunSimulation"](sess)


def measure_vdiff_res(ws):
    # Try latch input style nodes first; fallback to known output pair.
    candidates = [
        'abs(average(v("/LAT_P" ?result "tran")-v("/LAT_N" ?result "tran")))',
        'abs(average(v("/SA_INP" ?result "tran")-v("/SA_INN" ?result "tran")))',
        'abs(average(v("/OUT_PAD" ?result "tran")-v("/OUT_REP" ?result "tran")))',
        'abs(average(v("/net1" ?result "tran")-v("/net2" ?result "tran")))',
    ]
    for expr in candidates:
        v = safe_float(ws, expr)
        if v is not None:
            return v, expr
    return None, None


def measure_saturation_ok(ws):
    # Best effort saturation check for likely input devices.
    checks = [
        'OP("/M1" "region")',
        'OP("/M2" "region")',
        'OP("/M3" "region")',
        'OP("/M4" "region")',
    ]
    got_any = False
    all_sat = True
    details = {}
    for expr in checks:
        v = safe_eval(ws, expr)
        if v is None:
            continue
        got_any = True
        s = str(v)
        details[expr] = s
        if s not in {"2", "saturation", "sat", "SAT"}:
            all_sat = False
    if not got_any:
        return None, details
    return all_sat, details


def measure_rl_28g(ws):
    expr = 'db20(mag(value(v("/s11" ?result "sp") 2.8e10)))'
    v = safe_float(ws, expr)
    if v is not None:
        return v, expr
    return None, expr


def set_initial(ws):
    for k, v in INIT_VARS.items():
        set_var(ws, k, v)


def main():
    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()

    safe_eval(
        ws,
        "asiChangeAnalysis(asiGetCurrentSession() ?name 'sp ?enable t ?start \"100M\" ?stop \"60G\" ?sweepType 'log ?dec 60)",
    )

    set_initial(ws)
    # Lock main-path multipliers to golden values throughout optimization.
    set_var(ws, "M_MAIN", GOLD_M_MAIN)
    set_var(ws, "M_MAIN_BTM", GOLD_M_MAIN_BTM)
    run_sim(ws, sess)

    # Phase 1: DC static alignment.
    phase1_rows = []
    for nfin_main, m_rep, m_rep_btm in itertools.product(PHASE1_NFIN_MAIN, PHASE1_M_REP, PHASE1_M_REP_BTM):
        set_var(ws, "M_MAIN", GOLD_M_MAIN)
        set_var(ws, "M_MAIN_BTM", GOLD_M_MAIN_BTM)
        set_var(ws, "nfin_main", nfin_main)
        set_var(ws, "M_REP", m_rep)
        set_var(ws, "M_REP_BTM", m_rep_btm)

        run_sim(ws, sess)

        vdiff, vexpr = measure_vdiff_res(ws)
        sat_ok, sat_details = measure_saturation_ok(ws)

        if vdiff is None:
            continue

        rec = {
            "nfin_main": nfin_main,
            "M_REP": m_rep,
            "M_REP_BTM": m_rep_btm,
            "vdiff_res_v": vdiff,
            "vdiff_expr": vexpr,
            "sat_ok": sat_ok,
            "sat_details": sat_details,
            "pass_phase1": (vdiff < 5e-3) and (sat_ok is not False),
        }
        phase1_rows.append(rec)

    if not phase1_rows:
        raise RuntimeError("Phase1 produced no measurable points.")

    phase1_sorted = sorted(phase1_rows, key=lambda r: (0 if r["pass_phase1"] else 1, r["vdiff_res_v"]))
    best1 = phase1_sorted[0]

    # Apply Phase1 best before Phase2.
    set_var(ws, "nfin_main", best1["nfin_main"])
    set_var(ws, "M_MAIN", GOLD_M_MAIN)
    set_var(ws, "M_MAIN_BTM", GOLD_M_MAIN_BTM)
    set_var(ws, "M_REP", best1["M_REP"])
    set_var(ws, "M_REP_BTM", best1["M_REP_BTM"])

    # Phase 2: 28GHz return loss optimization.
    phase2_rows = []
    for r, c, avddl in itertools.product(PHASE2_RES, PHASE2_CAP, PHASE2_AVDDL):
        set_var(ws, "Vin_res", r)
        set_var(ws, "Vrep_res", r)
        set_var(ws, "Vin_cap", c)
        set_var(ws, "Vrep_cap", c)
        set_var(ws, "AVDDL", avddl)

        run_sim(ws, sess)

        rl28, rexpr = measure_rl_28g(ws)
        if rl28 is None:
            continue

        rec = {
            "Vin_res": r,
            "Vrep_res": r,
            "Vin_cap": c,
            "Vrep_cap": c,
            "AVDDL": avddl,
            "rl28_db": rl28,
            "rl_expr": rexpr,
            "pass_phase2": rl28 < -10.0,
        }
        phase2_rows.append(rec)

    if not phase2_rows:
        raise RuntimeError("Phase2 produced no measurable points.")

    phase2_sorted = sorted(phase2_rows, key=lambda r: (0 if r["pass_phase2"] else 1, r["rl28_db"]))
    best2 = phase2_sorted[0]

    rl28_unique = sorted({round(r["rl28_db"], 9) for r in phase2_rows})
    phase2_insensitive = len(rl28_unique) == 1

    # Set final best vars.
    set_var(ws, "nfin_main", best1["nfin_main"])
    set_var(ws, "M_MAIN", GOLD_M_MAIN)
    set_var(ws, "M_MAIN_BTM", GOLD_M_MAIN_BTM)
    set_var(ws, "M_REP", best1["M_REP"])
    set_var(ws, "M_REP_BTM", best1["M_REP_BTM"])

    set_var(ws, "Vin_res", best2["Vin_res"])
    set_var(ws, "Vrep_res", best2["Vrep_res"])
    set_var(ws, "Vin_cap", best2["Vin_cap"])
    set_var(ws, "Vrep_cap", best2["Vrep_cap"])
    set_var(ws, "AVDDL", best2["AVDDL"])

    run_sim(ws, sess)

    payload = {
        "init_vars_applied": INIT_VARS,
        "main_path_locked_to_golden": {
            "M_MAIN": GOLD_M_MAIN,
            "M_MAIN_BTM": GOLD_M_MAIN_BTM,
        },
        "phase1": {
            "goal": "Vdiff_res < 5mV and input devices in saturation",
            "best": best1,
            "num_points": len(phase1_rows),
            "num_pass": len([r for r in phase1_rows if r["pass_phase1"]]),
            "top10": phase1_sorted[:10],
        },
        "phase2": {
            "goal": "Return loss at 28GHz below -10dB (more negative is better)",
            "best": best2,
            "num_points": len(phase2_rows),
            "num_pass": len([r for r in phase2_rows if r["pass_phase2"]]),
            "insensitive_warning": phase2_insensitive,
            "unique_rl28_values": rl28_unique,
            "top10": phase2_sorted[:10],
        },
    }

    OUT.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps({
        "phase1_best": best1,
        "phase2_best": best2,
        "out": str(OUT),
    }, indent=2))


if __name__ == "__main__":
    main()
