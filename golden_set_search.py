from __future__ import annotations

import json
from itertools import product
from pathlib import Path

from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
OUT = ROOT / "golden_set_result.json"

F_START = 1e8
F_STOP = 56e9

MAX_RATIO_ERR_PCT = 2.5
MAX_VDELTA_ABS = 0.01
S11_LIMIT_DB = -10.0

# Keep physical M ratios at 8 for main/replica pairs.
M_PAIRS = [
    (16, 2),
    (24, 3),
    (32, 4),
    (64, 8),
]

M_BTM_PAIRS = [
    (16, 2),
    (24, 3),
    (32, 4),
    (64, 8),
    (128, 16),
]

R_REP_VALUES = [320, 400, 480, 560, 800, 1080]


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


def set_var(ws, name: str, val):
    safe_eval(ws, f'asiSetDesignVarVal(asiGetCurrentSession() "{name}" "{val}")')


def force_renetlist(ws, sess):
    safe_eval(ws, "asiGenerateNetlist(asiGetCurrentSession())")
    try:
        ws["asiNetlist"](sess)
    except Exception:
        pass


def measure_currents(ws):
    i_main = safe_float(ws, 'value(i("/V1/PLUS" ?result "dc") 0)')
    i_rep = safe_float(ws, 'value(i("/V6/PLUS" ?result "dc") 0)')

    if i_main is None:
        i_main = safe_float(ws, 'average(i("/V1/PLUS" ?result "tran"))')
    if i_rep is None:
        i_rep = safe_float(ws, 'average(i("/V6/PLUS" ?result "tran"))')

    if i_main is None:
        i_main = safe_float(ws, 'average(i("/V1/MINUS" ?result "tran"))')
    if i_rep is None:
        i_rep = safe_float(ws, 'average(i("/V6/MINUS" ?result "tran"))')

    return i_main, i_rep


def measure_vdelta(ws):
    vdelta = safe_float(ws, 'average(v("/OUT_PAD" ?result "tran")-v("/OUT_REP" ?result "tran"))')
    if vdelta is None:
        vdelta = safe_float(ws, 'average(v("/net1" ?result "tran")-v("/net2" ?result "tran"))')
    return vdelta


def measure_worst_s11(ws):
    return safe_float(ws, f'ymax(clip(db20(mag(v("/s11" ?result "sp"))) {F_START:.6e} {F_STOP:.6e}))')


def read_dvars(ws):
    raw = safe_eval(ws, "asiGetDesignVarList(asiGetCurrentSession())")
    out = {}
    if not raw:
        return out
    for p in raw:
        if isinstance(p, (list, tuple)) and len(p) >= 2:
            out[str(p[0])] = str(p[1])
    return out


def rank_key(r):
    return (
        0 if r["pass_all"] else 1,
        r["worst_s11_below_56ghz_db"] if r["worst_s11_below_56ghz_db"] is not None else 1e9,
        r["current_ratio_error_pct"] if r["current_ratio_error_pct"] is not None else 1e9,
        abs(r["vdelta_avg"]) if r["vdelta_avg"] is not None else 1e9,
    )


def main():
    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()

    # Ensure SP run band covers requested region.
    safe_eval(
        ws,
        "asiChangeAnalysis(asiGetCurrentSession() ?name 'sp ?enable t ?start \"100M\" ?stop \"60G\" ?sweepType 'log ?dec 60)",
    )

    dvars = read_dvars(ws)

    required = ["M_MAIN", "M_REP", "M_MAIN_BTM", "M_REP_BTM", "R_REP"]
    missing = [v for v in required if v not in dvars]
    if missing:
        raise RuntimeError(f"Missing expected design vars in ADE: {missing}")

    rows = []

    for (m_main, m_rep), (m_main_btm, m_rep_btm), r_rep in product(M_PAIRS, M_BTM_PAIRS, R_REP_VALUES):
        set_var(ws, "M_MAIN", m_main)
        set_var(ws, "M_REP", m_rep)
        set_var(ws, "M_MAIN_BTM", m_main_btm)
        set_var(ws, "M_REP_BTM", m_rep_btm)
        set_var(ws, "R_REP", r_rep)

        force_renetlist(ws, sess)
        ws["asiRunSimulation"](sess)

        i_main, i_rep = measure_currents(ws)
        vdelta = measure_vdelta(ws)
        worst_s11 = measure_worst_s11(ws)

        if i_main is None or i_rep is None or i_rep == 0 or worst_s11 is None:
            continue

        ratio = abs(i_main / i_rep)

        # Compare against physical M ratio, and in this sweep M ratio is fixed to 8.
        m_ratio = float(m_main) / float(m_rep)
        ratio_target = m_ratio
        ratio_err_pct = abs(ratio - ratio_target) / max(abs(ratio_target), 1e-15) * 100.0

        pass_ratio = ratio_err_pct <= MAX_RATIO_ERR_PCT
        pass_v = (vdelta is not None) and (abs(vdelta) <= MAX_VDELTA_ABS)
        pass_s11 = worst_s11 < S11_LIMIT_DB

        rec = {
            "M_Main": m_main,
            "M_Rep": m_rep,
            "M_Main_BTM": m_main_btm,
            "M_Rep_BTM": m_rep_btm,
            "R_Rep": r_rep,
            "m_ratio_target": ratio_target,
            "current_ratio_measured": ratio,
            "current_ratio_error_pct": ratio_err_pct,
            "vdelta_avg": vdelta,
            "worst_s11_below_56ghz_db": worst_s11,
            "pass_ratio": pass_ratio,
            "pass_vdelta": pass_v,
            "pass_s11": pass_s11,
            "pass_all": pass_ratio and pass_v and pass_s11,
        }
        rows.append(rec)

    if not rows:
        raise RuntimeError("No valid points produced measurable outputs.")

    rows_sorted = sorted(rows, key=rank_key)
    passing = [r for r in rows_sorted if r["pass_all"]]
    best = passing[0] if passing else rows_sorted[0]

    # Set best back into ADE.
    set_var(ws, "M_MAIN", best["M_Main"])
    set_var(ws, "M_REP", best["M_Rep"])
    set_var(ws, "M_MAIN_BTM", best["M_Main_BTM"])
    set_var(ws, "M_REP_BTM", best["M_Rep_BTM"])
    set_var(ws, "R_REP", best["R_Rep"])
    force_renetlist(ws, sess)

    payload = {
        "requirements": {
            "current_ratio_target": "I_main/I_rep = M_main/M_rep (here ratio target=8)",
            "max_current_ratio_error_pct": MAX_RATIO_ERR_PCT,
            "v_out_delta_abs_max": MAX_VDELTA_ABS,
            "worst_s11_limit_below_56ghz_db": S11_LIMIT_DB,
        },
        "num_evaluated": len(rows),
        "num_passing": len(passing),
        "best_point": best,
        "top10": rows_sorted[:10],
    }

    OUT.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps({
        "num_evaluated": len(rows),
        "num_passing": len(passing),
        "best_point": best,
        "out": str(OUT),
    }, indent=2))


if __name__ == "__main__":
    main()
