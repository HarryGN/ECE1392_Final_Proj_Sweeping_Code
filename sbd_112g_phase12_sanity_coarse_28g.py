from __future__ import annotations

import itertools
import json
from pathlib import Path

from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
OUT = ROOT / "sbd_112g_phase12_sanity_coarse_28g_result.json"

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

PHASE1_SANITY = [
    (10, 6, 3),
    (12, 8, 4),
    (14, 10, 5),
]

PHASE1_NFIN_MAIN = [8, 10, 12, 14, 16]
PHASE1_M_REP = [4, 6, 8, 10]
PHASE1_M_REP_BTM = [2, 3, 4, 5]

PHASE2_SANITY = [
    ("12k", "25f", "0.45"),
    ("8k", "20f", "0.50"),
    ("16k", "35f", "0.40"),
]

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


def set_var(ws, name: str, value):
    safe_eval(ws, f'asiSetDesignVarVal(asiGetCurrentSession() "{name}" "{value}")')


def run_sim(ws, sess):
    safe_eval(ws, "asiGenerateNetlist(asiGetCurrentSession())")
    try:
        ws["asiNetlist"](sess)
    except Exception:
        pass
    ws["asiRunSimulation"](sess)


def measure_vdiff_res(ws):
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
    checks = [
        'OP("/M1" "region")',
        'OP("/M2" "region")',
        'OP("/M3" "region")',
        'OP("/M4" "region")',
    ]
    any_found = False
    all_sat = True
    details = {}
    for e in checks:
        v = safe_eval(ws, e)
        if v is None:
            continue
        any_found = True
        s = str(v)
        details[e] = s
        if s not in {"2", "sat", "SAT", "saturation"}:
            all_sat = False
    if not any_found:
        return None, details
    return all_sat, details


def measure_phase2_metrics(ws):
    rl28_expr = 'db20(mag(value(v("/s11" ?result "sp") 2.8e10)))'
    boost_expr = 'db20(mag(value(v("/s11" ?result "sp") 2.8e10)))-db20(mag(value(v("/s11" ?result "sp") 1.0e8)))'
    rl28 = safe_float(ws, rl28_expr)
    boost28 = safe_float(ws, boost_expr)
    return rl28, boost28, rl28_expr, boost_expr


def apply_init(ws, dvar_names):
    for k, v in INIT_VARS.items():
        if k in dvar_names:
            set_var(ws, k, v)


def apply_vdc_08_if_present(ws, dvar_names):
    # Best-effort mapping for user-requested TX Main and RX(p2) DC inputs.
    vdc_candidates = [
        "vdc_tx_main",
        "VDC_TX_MAIN",
        "tx_main_vdc",
        "V_TX_MAIN",
        "vtx_main",
        "VTX_MAIN",
        "vdc_p2",
        "VDC_P2",
        "p2_vdc",
        "VP2",
        "v_p2",
        "V_P2",
    ]
    touched = []
    for n in vdc_candidates:
        if n in dvar_names:
            set_var(ws, n, "0.8")
            touched.append(n)
    return touched


def main():
    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()

    dvars = safe_eval(ws, "asiGetDesignVarList(asiGetCurrentSession())")
    dvar_names = {str(p[0]) for p in dvars} if isinstance(dvars, list) else set()

    safe_eval(
        ws,
        "asiChangeAnalysis(asiGetCurrentSession() ?name 'sp ?enable t ?start \"100M\" ?stop \"60G\" ?sweepType 'log ?dec 60)",
    )

    apply_init(ws, dvar_names)
    touched_vdc = apply_vdc_08_if_present(ws, dvar_names)

    # lock golden main path
    if "M_MAIN" in dvar_names:
        set_var(ws, "M_MAIN", GOLD_M_MAIN)
    if "M_MAIN_BTM" in dvar_names:
        set_var(ws, "M_MAIN_BTM", GOLD_M_MAIN_BTM)

    # Phase1 sanity
    phase1_sanity = []
    for nfin_main, m_rep, m_rep_btm in PHASE1_SANITY:
        if "nfin_main" in dvar_names:
            set_var(ws, "nfin_main", nfin_main)
        if "M_REP" in dvar_names:
            set_var(ws, "M_REP", m_rep)
        if "M_REP_BTM" in dvar_names:
            set_var(ws, "M_REP_BTM", m_rep_btm)

        run_sim(ws, sess)
        vdiff, vexpr = measure_vdiff_res(ws)
        sat_ok, sat_details = measure_saturation_ok(ws)
        phase1_sanity.append(
            {
                "point": {"nfin_main": nfin_main, "M_REP": m_rep, "M_REP_BTM": m_rep_btm},
                "vdiff_res_v": vdiff,
                "vdiff_expr": vexpr,
                "sat_ok": sat_ok,
                "sat_details": sat_details,
            }
        )

    # Phase2 sanity
    phase2_sanity = []
    for r, c, avddl in PHASE2_SANITY:
        if "Vin_res" in dvar_names:
            set_var(ws, "Vin_res", r)
        if "Vrep_res" in dvar_names:
            set_var(ws, "Vrep_res", r)
        if "Vin_cap" in dvar_names:
            set_var(ws, "Vin_cap", c)
        if "Vrep_cap" in dvar_names:
            set_var(ws, "Vrep_cap", c)
        if "AVDDL" in dvar_names:
            set_var(ws, "AVDDL", avddl)

        run_sim(ws, sess)
        rl28, boost28, rl_expr, boost_expr = measure_phase2_metrics(ws)
        phase2_sanity.append(
            {
                "point": {"Vin_res": r, "Vin_cap": c, "AVDDL": avddl},
                "rl28_db": rl28,
                "boost28_over_lf_db": boost28,
                "rl_expr": rl_expr,
                "boost_expr": boost_expr,
            }
        )

    # Phase1 coarse
    phase1_rows = []
    for nfin_main, m_rep, m_rep_btm in itertools.product(PHASE1_NFIN_MAIN, PHASE1_M_REP, PHASE1_M_REP_BTM):
        if "nfin_main" in dvar_names:
            set_var(ws, "nfin_main", nfin_main)
        if "M_REP" in dvar_names:
            set_var(ws, "M_REP", m_rep)
        if "M_REP_BTM" in dvar_names:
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
        raise RuntimeError("Phase1 coarse produced no measurable points.")

    phase1_sorted = sorted(phase1_rows, key=lambda r: (0 if r["pass_phase1"] else 1, r["vdiff_res_v"]))
    best1 = phase1_sorted[0]

    if "nfin_main" in dvar_names:
        set_var(ws, "nfin_main", best1["nfin_main"])
    if "M_REP" in dvar_names:
        set_var(ws, "M_REP", best1["M_REP"])
    if "M_REP_BTM" in dvar_names:
        set_var(ws, "M_REP_BTM", best1["M_REP_BTM"])

    # Phase2 coarse
    phase2_rows = []
    for r, c, avddl in itertools.product(PHASE2_RES, PHASE2_CAP, PHASE2_AVDDL):
        if "Vin_res" in dvar_names:
            set_var(ws, "Vin_res", r)
        if "Vrep_res" in dvar_names:
            set_var(ws, "Vrep_res", r)
        if "Vin_cap" in dvar_names:
            set_var(ws, "Vin_cap", c)
        if "Vrep_cap" in dvar_names:
            set_var(ws, "Vrep_cap", c)
        if "AVDDL" in dvar_names:
            set_var(ws, "AVDDL", avddl)

        run_sim(ws, sess)
        rl28, boost28, rl_expr, boost_expr = measure_phase2_metrics(ws)
        if rl28 is None or boost28 is None:
            continue

        phase2_rows.append(
            {
                "Vin_res": r,
                "Vrep_res": r,
                "Vin_cap": c,
                "Vrep_cap": c,
                "AVDDL": avddl,
                "rl28_db": rl28,
                "boost28_over_lf_db": boost28,
                "rl_expr": rl_expr,
                "boost_expr": boost_expr,
                "pass_phase2": boost28 >= 4.2,
            }
        )

    if not phase2_rows:
        raise RuntimeError("Phase2 coarse produced no measurable points.")

    phase2_sorted = sorted(phase2_rows, key=lambda r: (0 if r["pass_phase2"] else 1, -r["boost28_over_lf_db"]))
    best2 = phase2_sorted[0]

    unique_boost = sorted({round(r["boost28_over_lf_db"], 9) for r in phase2_rows})

    payload = {
        "note": "Phase1/Phase2 sanity then coarse run at 28GHz as requested.",
        "main_locked_golden": {"M_MAIN": GOLD_M_MAIN, "M_MAIN_BTM": GOLD_M_MAIN_BTM},
        "vdc_0p8_mapped_vars": touched_vdc,
        "phase1_sanity": phase1_sanity,
        "phase2_sanity": phase2_sanity,
        "phase1_coarse": {
            "num_points": len(phase1_rows),
            "num_pass": len([r for r in phase1_rows if r["pass_phase1"]]),
            "best": best1,
            "top10": phase1_sorted[:10],
        },
        "phase2_coarse": {
            "num_points": len(phase2_rows),
            "num_pass": len([r for r in phase2_rows if r["pass_phase2"]]),
            "best": best2,
            "unique_boost_values": unique_boost,
            "insensitive_warning": len(unique_boost) == 1,
            "top10": phase2_sorted[:10],
        },
    }

    OUT.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps({
        "phase1_best": best1,
        "phase2_best": best2,
        "phase2_insensitive": len(unique_boost) == 1,
        "out": str(OUT),
    }, indent=2))


if __name__ == "__main__":
    main()
