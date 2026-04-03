from __future__ import annotations

import json
import random
from pathlib import Path

from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
OUT = ROOT / "sp_rl56_current_match_result.json"

F_START = 1e8
F_LIMIT = 56e9

# Hard constraints.
RL_LIMIT_DB = -10.0
CURRENT_MATCH_REL = 0.10  # 10% mismatch max

# Smart random + local search budget.
COARSE_EVALS = 260
MAX_TOTAL = 520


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


def force_renetlist(ws, sess):
    safe_eval(ws, "asiGenerateNetlist(asiGetCurrentSession())")
    try:
        ws["asiNetlist"](sess)
    except Exception:
        pass


def set_var(ws, name: str, value: int):
    safe_eval(ws, f'asiSetDesignVarVal(asiGetCurrentSession() "{name}" "{value}")')


def read_dvars(ws):
    raw = safe_eval(ws, "asiGetDesignVarList(asiGetCurrentSession())")
    out = {}
    if not raw:
        return out
    for p in raw:
        if isinstance(p, (list, tuple)) and len(p) >= 2:
            out[str(p[0])] = str(p[1])
    return out


def measure_worst_rl(ws):
    return safe_float(
        ws,
        f'ymax(clip(db20(mag(v("/s11" ?result "sp"))) {F_START:.6e} {F_LIMIT:.6e}))',
    )


def measure_rl28(ws):
    return safe_float(ws, 'db20(mag(value(v("/s11" ?result "sp") 2.8e10)))')


def measure_current_pair(ws):
    # Try DC first, then transient-average fallbacks.
    main = safe_float(ws, 'value(i("/V1/PLUS" ?result "dc") 0)')
    rep = safe_float(ws, 'value(i("/V6/PLUS" ?result "dc") 0)')

    if main is None:
        main = safe_float(ws, 'average(i("/V1/PLUS" ?result "tran"))')
    if rep is None:
        rep = safe_float(ws, 'average(i("/V6/PLUS" ?result "tran"))')

    if main is None:
        main = safe_float(ws, 'average(i("/V1/MINUS" ?result "tran"))')
    if rep is None:
        rep = safe_float(ws, 'average(i("/V6/MINUS" ?result "tran"))')

    return main, rep


def current_match_metric(main_i: float | None, rep_i: float | None):
    if main_i is None or rep_i is None:
        return None
    den = max(abs(main_i), abs(rep_i), 1e-15)
    return abs(main_i - rep_i) / den


def score(rec: dict):
    # Prioritize passing points. If failing, push down by violation magnitude.
    rl_violation = max(0.0, rec["worst_rl_db_0p1_56g"] - RL_LIMIT_DB)
    cm = rec["current_mismatch_rel"]
    cm_violation = 1e3 if cm is None else max(0.0, cm - CURRENT_MATCH_REL)
    return (0 if rec["pass_all"] else 1, rl_violation + 8.0 * cm_violation, rec["rl28_db"] if rec["rl28_db"] is not None else 1e9)


def main():
    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()

    safe_eval(
        ws,
        "asiChangeAnalysis(asiGetCurrentSession() ?name 'sp ?enable t ?start \"100M\" ?stop \"60G\" ?sweepType 'log ?dec 60)",
    )

    dvars = read_dvars(ws)
    names = sorted(dvars.keys())

    # Candidate sweep variables based on currently available vars.
    sweep_vars = [v for v in ["M_MAIN_BTM", "M_REP_BTM", "M_MAIN", "M_REP", "Nfin"] if v in dvars]
    if not sweep_vars:
        raise RuntimeError("No expected sizing variables found in ADE design var list.")

    value_map = {}
    for n in sweep_vars:
        u = n.upper()
        if "MAIN" in u:
            value_map[n] = [8, 16, 24, 32, 48, 64, 96, 128]
        elif "REP" in u:
            value_map[n] = [2, 4, 6, 8, 10, 12, 16, 24, 32]
        elif "NFIN" in u:
            value_map[n] = [2, 4, 6]
        else:
            value_map[n] = [int(dvars[n])] if str(dvars[n]).isdigit() else [1, 2, 4]

    random.seed(20260401)
    cache = {}

    def eval_combo(combo: dict):
        key = tuple((k, combo[k]) for k in sorted(combo.keys()))
        if key in cache:
            return cache[key]

        for k, v in combo.items():
            set_var(ws, k, v)

        force_renetlist(ws, sess)
        ws["asiRunSimulation"](sess)

        worst_rl = measure_worst_rl(ws)
        rl28 = measure_rl28(ws)
        i_main, i_rep = measure_current_pair(ws)
        cm = current_match_metric(i_main, i_rep)

        if worst_rl is None:
            cache[key] = None
            return None

        pass_rl = worst_rl < RL_LIMIT_DB
        pass_i = (cm is not None) and (cm <= CURRENT_MATCH_REL)

        rec = {
            "vars": combo,
            "worst_rl_db_0p1_56g": worst_rl,
            "rl28_db": rl28,
            "i_main": i_main,
            "i_rep": i_rep,
            "current_mismatch_rel": cm,
            "pass_rl": pass_rl,
            "pass_current_match": pass_i,
            "pass_all": pass_rl and pass_i,
        }
        cache[key] = rec
        return rec

    records = []

    # Coarse random search.
    for _ in range(COARSE_EVALS):
        combo = {k: random.choice(value_map[k]) for k in sweep_vars}
        rec = eval_combo(combo)
        if rec is not None:
            records.append(rec)

    # Local refinement around best coarse points.
    seeds = sorted(records, key=score)[:18]
    for seed in seeds:
        if len(cache) >= MAX_TOTAL:
            break
        base = seed["vars"]
        for sv in sweep_vars:
            vals = value_map[sv]
            i0 = vals.index(base[sv]) if base[sv] in vals else 0
            for idx in sorted(set([max(0, i0 - 1), i0, min(len(vals) - 1, i0 + 1)])):
                if len(cache) >= MAX_TOTAL:
                    break
                combo = dict(base)
                combo[sv] = vals[idx]
                rec = eval_combo(combo)
                if rec is not None:
                    records.append(rec)

    uniq = {}
    for r in records:
        k = tuple((n, r["vars"][n]) for n in sorted(r["vars"].keys()))
        uniq[k] = r
    records = list(uniq.values())

    passing = [r for r in records if r["pass_all"]]
    best = sorted(passing, key=lambda r: (r["worst_rl_db_0p1_56g"], r["rl28_db"]))[0] if passing else None
    best_fallback = sorted(records, key=score)[0] if records else None

    chosen = best if best is not None else best_fallback
    if chosen is not None:
        for k, v in chosen["vars"].items():
            set_var(ws, k, v)
        force_renetlist(ws, sess)

    payload = {
        "requirements": {
            "rl_before_56g_db": f"< {RL_LIMIT_DB}",
            "tx_main_replica_current_match_rel": f"<= {CURRENT_MATCH_REL}",
            "current_match_definition": "abs(I_main-I_rep)/max(|I_main|,|I_rep|)",
        },
        "sweep_vars": sweep_vars,
        "value_map": value_map,
        "num_evaluated": len(records),
        "num_cached": len(cache),
        "num_passing": len(passing),
        "best_passing": best,
        "best_available": best_fallback,
        "top10": sorted(records, key=score)[:10],
        "design_vars_visible": names,
    }

    OUT.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps({
        "num_evaluated": payload["num_evaluated"],
        "num_passing": payload["num_passing"],
        "best_passing": best,
        "best_available": best_fallback,
        "out": str(OUT),
    }, indent=2))


if __name__ == "__main__":
    main()
