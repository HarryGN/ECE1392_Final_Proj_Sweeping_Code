from __future__ import annotations

import json
import random
from pathlib import Path

from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
OUT = ROOT / "sp_56g_search_result.json"

# Smart-search space.
M_MAIN_GRID = list(range(4, 31, 2))
M_REP_GRID = list(range(1, 11))
R_REP_GRID = list(range(200, 4001, 200))

COARSE_SAMPLE_COUNT = 320
TOP_SEEDS_FOR_REFINE = 24
MAX_TOTAL_EVAL = 700
STAGE3_MAX_EXTRA = 950

F_START = 1e8
F_LIMIT = 56e9


def fnum(ws, expr: str):
    try:
        v = ws["evalstring"](expr)
        if v is None:
            return None
        return float(v)
    except Exception:
        return None


def run_case(ws, s, m_main: int, m_rep: int, r_rep: int):
    ws["evalstring"](f'asiSetDesignVarVal(asiGetCurrentSession() "M_MAIN" "{m_main}")')
    ws["evalstring"](f'asiSetDesignVarVal(asiGetCurrentSession() "M_REP" "{m_rep}")')
    ws["evalstring"](f'asiSetDesignVarVal(asiGetCurrentSession() "R_REP" "{r_rep}")')

    try:
        ws["asiNetlist"](s)
    except Exception:
        pass
    ws["asiRunSimulation"](s)

    max_rl = fnum(
        ws,
        f'ymax(clip(db20(mag(v("/s11" ?result "sp"))) {F_START:.6e} {F_LIMIT:.6e}))',
    )
    min_rl = fnum(
        ws,
        f'ymin(clip(db20(mag(v("/s11" ?result "sp"))) {F_START:.6e} {F_LIMIT:.6e}))',
    )
    if max_rl is None or min_rl is None:
        return None

    pass_10db = bool(max_rl < -10.0)

    ratio = fnum(ws, 'abs(average(i("/V1/MINUS" ?result "tran"))/average(i("/V6/MINUS" ?result "tran")))')
    residual = fnum(ws, 'peakToPeak(v("/OUT_PAD" ?result "tran")-v("/OUT_REP" ?result "tran"))')
    if residual is None:
        residual = fnum(ws, 'peakToPeak(v("/net1" ?result "tran")-v("/net2" ?result "tran"))')

    return {
        "M_MAIN": m_main,
        "M_REP": m_rep,
        "R_REP": r_rep,
        "pass_s11_under_minus10_to_56g": pass_10db,
        "worst_rl_db_0p1_to_56g": max_rl,
        "best_rl_db_0p1_to_56g": min_rl,
        "ratio": ratio,
        "residual": residual,
    }


def rank_key(rec: dict):
    # Passing points rank first; within each class, lower (more negative) worst RL is better.
    return (0 if rec["pass_s11_under_minus10_to_56g"] else 1, rec["worst_rl_db_0p1_to_56g"])


def clamp(v: int, lo: int, hi: int):
    return max(lo, min(hi, v))


def refine_neighbors(seed: dict):
    mm0 = int(seed["M_MAIN"])
    mr0 = int(seed["M_REP"])
    rr0 = int(seed["R_REP"])

    mm_vals = {
        clamp(mm0 + d, min(M_MAIN_GRID), max(M_MAIN_GRID))
        for d in (-4, -2, 0, 2, 4)
    }
    mr_vals = {
        clamp(mr0 + d, min(M_REP_GRID), max(M_REP_GRID))
        for d in (-2, -1, 0, 1, 2)
    }
    rr_vals = {
        clamp(rr0 + d, min(R_REP_GRID), max(R_REP_GRID))
        for d in (-400, -200, -100, 0, 100, 200, 400)
    }

    out = []
    for mm in sorted(mm_vals):
        for mr in sorted(mr_vals):
            for rr in sorted(rr_vals):
                out.append((mm, mr, rr))
    return out


def main():
    ws = Workspace.open(5055)
    s = ws["asiGetCurrentSession"]()

    # Force SP setup to 0.1 GHz to 70 GHz as requested, log sweep.
    try:
        ws["evalstring"](
            "asiChangeAnalysis(asiGetCurrentSession() ?name 'sp ?enable t ?start \"100M\" ?stop \"70G\" ?sweepType 'log ?dec 50)"
        )
    except Exception:
        pass

    all_results = []
    passing = []
    eval_cache = {}

    # Stage 1: broad randomized coarse sampling.
    random.seed(20260331)
    coarse_pool = [(mm, mr, rr) for mm in M_MAIN_GRID for mr in M_REP_GRID for rr in R_REP_GRID]
    random.shuffle(coarse_pool)
    coarse_pool = coarse_pool[:COARSE_SAMPLE_COUNT]

    def eval_point(mm: int, mr: int, rr: int):
        key = (mm, mr, rr)
        if key in eval_cache:
            return eval_cache[key]
        rec = run_case(ws, s, mm, mr, rr)
        eval_cache[key] = rec
        return rec

    for m_main, m_rep, r_rep in coarse_pool:
        rec = eval_point(m_main, m_rep, r_rep)
        if rec is None:
            continue
        all_results.append(rec)
        if rec["pass_s11_under_minus10_to_56g"]:
            passing.append(rec)

    # Stage 2: local refinement around best coarse seeds.
    seeds = sorted(all_results, key=rank_key)[:TOP_SEEDS_FOR_REFINE]
    for seed in seeds:
        for mm, mr, rr in refine_neighbors(seed):
            if len(eval_cache) >= MAX_TOTAL_EVAL:
                break
            rec = eval_point(mm, mr, rr)
            if rec is None:
                continue
            all_results.append(rec)
            if rec["pass_s11_under_minus10_to_56g"]:
                passing.append(rec)
        if len(eval_cache) >= MAX_TOTAL_EVAL:
            break

    # Stage 3: aggressive fine refinement around current best point.
    if all_results:
        best_seed = sorted(all_results, key=rank_key)[0]
        mm0 = int(best_seed["M_MAIN"])
        mr0 = int(best_seed["M_REP"])
        rr0 = int(best_seed["R_REP"])

        mm_vals = [v for v in range(max(1, mm0 - 4), mm0 + 5)]
        mr_vals = [v for v in range(max(1, mr0 - 2), mr0 + 3)]
        rr_vals = [v for v in range(max(100, rr0 - 700), rr0 + 701, 50)]

        extra_eval = 0
        for mm in mm_vals:
            for mr in mr_vals:
                for rr in rr_vals:
                    if extra_eval >= STAGE3_MAX_EXTRA:
                        break
                    rec = eval_point(mm, mr, rr)
                    extra_eval += 1
                    if rec is None:
                        continue
                    all_results.append(rec)
                    if rec["pass_s11_under_minus10_to_56g"]:
                        passing.append(rec)
                if extra_eval >= STAGE3_MAX_EXTRA:
                    break
            if extra_eval >= STAGE3_MAX_EXTRA:
                break

    # Keep unique records only.
    unique = {}
    for rec in all_results:
        unique[(rec["M_MAIN"], rec["M_REP"], rec["R_REP"])] = rec
    all_results = list(unique.values())
    passing = [r for r in all_results if r["pass_s11_under_minus10_to_56g"]]

    if all_results:
        best_margin = sorted(all_results, key=rank_key)[0]
    else:
        best_margin = None

    if best_margin is not None:
        b_mm = best_margin["M_MAIN"]
        b_mr = best_margin["M_REP"]
        b_rr = best_margin["R_REP"]
        ws["evalstring"](f'asiSetDesignVarVal(asiGetCurrentSession() "M_MAIN" "{b_mm}")')
        ws["evalstring"](f'asiSetDesignVarVal(asiGetCurrentSession() "M_REP" "{b_mr}")')
        ws["evalstring"](f'asiSetDesignVarVal(asiGetCurrentSession() "R_REP" "{b_rr}")')

    payload = {
        "requirement": "S11 < -10 dB for all frequencies in [0.1 GHz, 56 GHz]",
        "search_space": {
            "M_MAIN": [min(M_MAIN_GRID), max(M_MAIN_GRID), 2],
            "M_REP": [min(M_REP_GRID), max(M_REP_GRID), 1],
            "R_REP": [min(R_REP_GRID), max(R_REP_GRID), 200],
            "freq_eval_start_hz": F_START,
            "freq_eval_stop_hz": F_LIMIT,
            "eval_mode": "ymax/ymin of clipped SP waveform",
            "strategy": {
                "stage1_random_coarse_samples": COARSE_SAMPLE_COUNT,
                "stage2_refine_top_seeds": TOP_SEEDS_FOR_REFINE,
                "max_total_evaluations": MAX_TOTAL_EVAL,
                "stage3_local_integer_and_fine_r": STAGE3_MAX_EXTRA,
            },
        },
        "num_evaluated": len(all_results),
        "num_cached_total": len(eval_cache),
        "num_passing": len(passing),
        "first_passing": passing[0] if passing else None,
        "best_margin_even_if_failing": best_margin,
        "top10_by_priority": sorted(all_results, key=rank_key)[:10],
    }

    OUT.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps({
        "num_evaluated": payload["num_evaluated"],
        "num_passing": payload["num_passing"],
        "first_passing": payload["first_passing"],
        "best_margin_even_if_failing": payload["best_margin_even_if_failing"],
        "out": str(OUT),
    }, indent=2))


if __name__ == "__main__":
    main()
