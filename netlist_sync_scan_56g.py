from __future__ import annotations

import json
import random
from pathlib import Path

from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
OUT = ROOT / "netlist_sync_scan_56g_result.json"

TARGET_FREQ = 56e9
CURRENT_TOL_ABS = 1e-12
CURRENT_TOL_REL = 1e-6

COARSE_RANDOM_EVALS = 240
REFINE_TOP_N = 16
MAX_TOTAL_EVALS = 520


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


def force_renetlist(ws, session):
    safe_eval(ws, "asiGenerateNetlist(asiGetCurrentSession())")
    try:
        ws["asiNetlist"](session)
    except Exception:
        pass


def set_design_var(ws, name: str, value: int | float):
    safe_eval(ws, f'asiSetDesignVarVal(asiGetCurrentSession() "{name}" "{value}")')


def get_design_vars(ws):
    raw = safe_eval(ws, "asiGetDesignVarList(asiGetCurrentSession())")
    out = {}
    if not raw:
        return out
    for pair in raw:
        if isinstance(pair, (list, tuple)) and len(pair) >= 2:
            out[str(pair[0])] = str(pair[1])
    return out


def measure_i_v1_plus(ws):
    # Prefer DC current if available; fallback to transient average.
    cur = safe_float(ws, 'value(i("/V1/PLUS" ?result "dc") 0)')
    if cur is None:
        cur = safe_float(ws, 'average(i("/V1/PLUS" ?result "tran"))')
    return cur


def measure_s11_56(ws):
    return safe_float(ws, f'db20(mag(value(v("/s11" ?result "sp") {TARGET_FREQ:.6e})))')


def run_case(ws, session, combo: dict):
    for k, v in combo.items():
        set_design_var(ws, k, v)

    force_renetlist(ws, session)
    ws["asiRunSimulation"](session)

    s11_56 = measure_s11_56(ws)
    i_v1 = measure_i_v1_plus(ws)

    if s11_56 is None:
        return None

    return {
        "vars": combo,
        "s11_56_db": s11_56,
        "i_v1_plus": i_v1,
    }


def detect_top_variant_vars(design_var_names: list[str]):
    top_vars = []
    for n in design_var_names:
        u = n.upper()
        if "TOP" in u and ("MAIN" in u or "REP" in u):
            top_vars.append(n)
    return sorted(set(top_vars))


def candidate_values_for(var_name: str):
    u = var_name.upper()
    if "MAIN" in u:
        return [8, 16, 24, 32, 48, 64, 96, 128]
    if "REP" in u:
        return [1, 2, 4, 8, 12, 16, 24, 32]
    return [1, 2, 4, 8, 16, 32]


def current_equal(a: float | None, b: float | None):
    if a is None or b is None:
        return True
    diff = abs(a - b)
    lim = max(CURRENT_TOL_ABS, CURRENT_TOL_REL * max(abs(a), abs(b), 1.0))
    return diff <= lim


def main():
    ws = Workspace.open(5055)
    session = ws["asiGetCurrentSession"]()

    # Ensure SP setup includes 0.1-70 GHz.
    safe_eval(
        ws,
        "asiChangeAnalysis(asiGetCurrentSession() ?name 'sp ?enable t ?start \"100M\" ?stop \"70G\" ?sweepType 'log ?dec 50)",
    )

    # Netlist synchronization gate.
    point_a = {"M_MAIN_BTM": 16, "M_REP_BTM": 2}
    point_b = {"M_MAIN_BTM": 128, "M_REP_BTM": 32}

    for k, v in point_a.items():
        set_design_var(ws, k, v)
    force_renetlist(ws, session)
    ws["asiRunSimulation"](session)
    i_a = measure_i_v1_plus(ws)

    for k, v in point_b.items():
        set_design_var(ws, k, v)
    force_renetlist(ws, session)
    ws["asiRunSimulation"](session)
    i_b = measure_i_v1_plus(ws)

    if current_equal(i_a, i_b):
        payload = {
            "status": "NETLIST STUCK",
            "point_a": {"vars": point_a, "i_v1_plus": i_a},
            "point_b": {"vars": point_b, "i_v1_plus": i_b},
            "message": "NETLIST STUCK",
        }
        OUT.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print("NETLIST STUCK")
        print(str(OUT))
        return

    # If netlist responds, proceed with smart scan.
    dvars = get_design_vars(ws)
    names = sorted(dvars.keys())
    top_vars = detect_top_variant_vars(names)

    sweep_vars = ["M_MAIN_BTM", "M_REP_BTM"] + [v for v in top_vars if v not in {"M_MAIN_BTM", "M_REP_BTM"}]

    value_map = {name: candidate_values_for(name) for name in sweep_vars}

    random.seed(20260401)

    evaluated = {}

    def eval_combo(combo: dict):
        key = tuple((k, combo[k]) for k in sorted(combo.keys()))
        if key in evaluated:
            return evaluated[key]
        rec = run_case(ws, session, combo)
        evaluated[key] = rec
        return rec

    # Coarse random scan.
    records = []
    for _ in range(COARSE_RANDOM_EVALS):
        combo = {k: random.choice(value_map[k]) for k in sweep_vars}
        rec = eval_combo(combo)
        if rec is not None:
            records.append(rec)

    # Local refinement around best coarse points (lower/more negative S11 is better).
    records_sorted = sorted(records, key=lambda r: r["s11_56_db"])
    seeds = records_sorted[:REFINE_TOP_N]

    for seed in seeds:
        if len(evaluated) >= MAX_TOTAL_EVALS:
            break
        base = seed["vars"]
        for sv in sweep_vars:
            vals = value_map[sv]
            try:
                idx = vals.index(base[sv])
            except ValueError:
                continue
            nbr_idx = sorted(set([max(0, idx - 1), idx, min(len(vals) - 1, idx + 1)]))
            for ni in nbr_idx:
                if len(evaluated) >= MAX_TOTAL_EVALS:
                    break
                combo = dict(base)
                combo[sv] = vals[ni]
                rec = eval_combo(combo)
                if rec is not None:
                    records.append(rec)

    uniq = {}
    for r in records:
        k = tuple((n, r["vars"][n]) for n in sorted(r["vars"].keys()))
        uniq[k] = r
    records = list(uniq.values())

    best = sorted(records, key=lambda r: r["s11_56_db"])[0] if records else None

    if best is not None:
        for k, v in best["vars"].items():
            set_design_var(ws, k, v)
        force_renetlist(ws, session)

    payload = {
        "status": "OK",
        "netlist_sync_gate": {
            "point_a": {"vars": point_a, "i_v1_plus": i_a},
            "point_b": {"vars": point_b, "i_v1_plus": i_b},
            "different": not current_equal(i_a, i_b),
        },
        "sweep_vars": sweep_vars,
        "sweep_value_map": value_map,
        "num_evaluated": len(records),
        "num_cached_total": len(evaluated),
        "best_by_s11_56_db": best,
        "top10": sorted(records, key=lambda r: r["s11_56_db"])[:10],
    }

    OUT.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps({
        "status": payload["status"],
        "i_a": i_a,
        "i_b": i_b,
        "sweep_vars": sweep_vars,
        "num_evaluated": payload["num_evaluated"],
        "best": best,
        "out": str(OUT),
    }, indent=2))


if __name__ == "__main__":
    main()
