from __future__ import annotations

import json
import time
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
OUT_JSON = ROOT / "replica_swing_midpoint_opt.json"
OUT_PNG = ROOT / "replica_swing_midpoint_opt.png"

T_STOP = 2.0e-9
N_SAMPLES = 121
SIGNALS = ["TX_1_OUT_PAD", "TX_0_OUT_PAD", "TX_0_OUT_REP"]


def E(ws, expr: str):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"__error__": str(ex)}


def is_ok(value):
    return value is not None and not isinstance(value, dict) and value != "nil"


def set_var(ws, name: str, value: str):
    E(ws, f'asiSetDesignVarVal(asiGetCurrentSession() "{name}" "{value}")')


def get_design_vars(ws) -> dict[str, str]:
    raw = E(ws, 'asiGetDesignVarList(asiGetCurrentSession())')
    out: dict[str, str] = {}
    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, (list, tuple)) and len(item) >= 2:
                out[str(item[0])] = str(item[1])
    return out


def run_tran(ws, sess) -> bool:
    E(ws, "asiGenerateNetlist(asiGetCurrentSession())")
    ws["asiRunSimulation"](sess)
    for _ in range(50):
        probe = E(ws, 'value(v("TX_0_OUT_REP" ?result "tran") 1n)')
        if is_ok(probe):
            return True
        time.sleep(0.25)
    return False


def sample_wave(ws, node: str, times: np.ndarray) -> np.ndarray:
    values = []
    for t_s in times:
        value = E(ws, f'value(v("{node}" ?result "tran") {t_s:.6e})')
        try:
            values.append(float(str(value)) if is_ok(value) else np.nan)
        except Exception:
            values.append(np.nan)
    return np.asarray(values, dtype=float)


def summarize_wave(values: np.ndarray) -> dict[str, float]:
    good = values[np.isfinite(values)]
    if good.size == 0:
        return {"low": np.nan, "high": np.nan, "pp": np.nan, "mid": np.nan}
    low = float(np.min(good))
    high = float(np.max(good))
    return {
        "low": low,
        "high": high,
        "pp": high - low,
        "mid": 0.5 * (high + low),
    }


def evaluate_point(ws, sess, times: np.ndarray, r_rep_load: int, nfin_rep: int, nfin_rep_btm: int) -> dict:
    set_var(ws, "R_Rep_Load", str(r_rep_load))
    set_var(ws, "nfin_REP", str(nfin_rep))
    set_var(ws, "nfin_REP_BTM", str(nfin_rep_btm))

    if not run_tran(ws, sess):
        return {
            "R_Rep_Load": r_rep_load,
            "nfin_REP": nfin_rep,
            "nfin_REP_BTM": nfin_rep_btm,
            "success": False,
        }

    waves = {name: sample_wave(ws, name, times) for name in SIGNALS}
    tx1 = summarize_wave(waves["TX_1_OUT_PAD"])
    tx0 = summarize_wave(waves["TX_0_OUT_PAD"])
    rep = summarize_wave(waves["TX_0_OUT_REP"])

    target_low = 0.5 * (tx1["low"] + tx0["low"])
    target_high = 0.5 * (tx1["high"] + tx0["high"])
    target_pp = 0.5 * (tx1["pp"] + tx0["pp"])
    target_mid = 0.5 * (tx1["mid"] + tx0["mid"])

    err_low = rep["low"] - target_low
    err_high = rep["high"] - target_high
    err_pp = rep["pp"] - target_pp
    err_mid = rep["mid"] - target_mid

    score = abs(err_low) + abs(err_high)

    return {
        "R_Rep_Load": r_rep_load,
        "nfin_REP": nfin_rep,
        "nfin_REP_BTM": nfin_rep_btm,
        "success": True,
        "TX_1_OUT_PAD": tx1,
        "TX_0_OUT_PAD": tx0,
        "TX_0_OUT_REP": rep,
        "target_low": target_low,
        "target_high": target_high,
        "target_pp": target_pp,
        "target_mid": target_mid,
        "err_low": err_low,
        "err_high": err_high,
        "err_pp": err_pp,
        "err_mid": err_mid,
        "score": score,
    }


def make_plot(results: list[dict], best: dict | None):
    ok_results = [r for r in results if r.get("success")]
    if not ok_results:
        return

    r_values = sorted(set(r["R_Rep_Load"] for r in ok_results))
    fig, axes = plt.subplots(1, len(r_values), figsize=(5 * len(r_values), 4), squeeze=False)
    axes = axes[0]

    for axis, r_value in zip(axes, r_values):
        subset = [r for r in ok_results if r["R_Rep_Load"] == r_value]
        xvals = sorted(set(r["nfin_REP"] for r in subset))
        yvals = sorted(set(r["nfin_REP_BTM"] for r in subset))
        matrix = np.full((len(yvals), len(xvals)), np.nan)
        for row in subset:
            yi = yvals.index(row["nfin_REP_BTM"])
            xi = xvals.index(row["nfin_REP"])
            matrix[yi, xi] = row["score"] * 1e3

        mesh = axis.imshow(matrix, origin="lower", aspect="auto", cmap="viridis")
        axis.set_xticks(range(len(xvals)))
        axis.set_xticklabels(xvals)
        axis.set_yticks(range(len(yvals)))
        axis.set_yticklabels(yvals)
        axis.set_xlabel("nfin_REP")
        axis.set_ylabel("nfin_REP_BTM")
        axis.set_title(f"R_Rep_Load={r_value} Ohm\n|err_low|+|err_high| [mV]")

        if best and best["R_Rep_Load"] == r_value:
            bx = xvals.index(best["nfin_REP"])
            by = yvals.index(best["nfin_REP_BTM"])
            axis.plot(bx, by, "r*", markersize=16)

        plt.colorbar(mesh, ax=axis, fraction=0.046, pad=0.04)

    plt.tight_layout()
    plt.savefig(OUT_PNG, dpi=160, bbox_inches="tight")
    plt.close()


def main():
    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()
    times = np.linspace(0.0, T_STOP, N_SAMPLES)

    vars_before = get_design_vars(ws)
    r_values = [50, 100, 300, 600, 1000]
    nfin_rep_values = [4, 8, 12, 16, 20]
    nfin_rep_btm_values = [4, 8, 12, 16, 20]

    print("=" * 88)
    print("Replica swing midpoint sweep")
    print("Target: TX_0_OUT_REP low/high ~= midpoint of TX_1_OUT_PAD and TX_0_OUT_PAD low/high")
    print(f"R_Rep_Load sweep: {r_values}")
    print(f"nfin_REP sweep: {nfin_rep_values}")
    print(f"nfin_REP_BTM sweep: {nfin_rep_btm_values}")
    print(f"Total points: {len(r_values) * len(nfin_rep_values) * len(nfin_rep_btm_values)}")
    print("=" * 88)

    results: list[dict] = []

    try:
        total = len(r_values) * len(nfin_rep_values) * len(nfin_rep_btm_values)
        count = 0
        for r_value in r_values:
            for nfin_rep in nfin_rep_values:
                for nfin_rep_btm in nfin_rep_btm_values:
                    count += 1
                    print(
                        f"[{count:03d}/{total:03d}] R_Rep_Load={r_value:4d}  nfin_REP={nfin_rep:2d}  nfin_REP_BTM={nfin_rep_btm:2d}",
                        end="  ",
                        flush=True,
                    )
                    row = evaluate_point(ws, sess, times, r_value, nfin_rep, nfin_rep_btm)
                    results.append(row)
                    if not row.get("success"):
                        print("TIMEOUT")
                        continue

                    print(
                        f"rep_low={row['TX_0_OUT_REP']['low']:+.4f}  rep_high={row['TX_0_OUT_REP']['high']:+.4f}  "
                        f"target_low={row['target_low']:+.4f}  target_high={row['target_high']:+.4f}  score={row['score']*1e3:.2f}mV"
                    )
    finally:
        for name in ["R_Rep_Load", "nfin_REP", "nfin_REP_BTM"]:
            if name in vars_before:
                set_var(ws, name, vars_before[name])

    ok_results = [r for r in results if r.get("success")]
    best = min(ok_results, key=lambda r: r["score"]) if ok_results else None

    r_sensitivity = {}
    for r_value in sorted(set(r["R_Rep_Load"] for r in ok_results)):
        subset = [r for r in ok_results if r["R_Rep_Load"] == r_value]
        if not subset:
            continue
        best_subset = min(subset, key=lambda r: r["score"])
        r_sensitivity[str(r_value)] = {
            "best_score": best_subset["score"],
            "best_nfin_REP": best_subset["nfin_REP"],
            "best_nfin_REP_BTM": best_subset["nfin_REP_BTM"],
            "best_rep_low": best_subset["TX_0_OUT_REP"]["low"],
            "best_rep_high": best_subset["TX_0_OUT_REP"]["high"],
        }

    make_plot(results, best)

    summary = {
        "objective": "Match TX_0_OUT_REP swing boundaries to the midpoint of TX_1_OUT_PAD and TX_0_OUT_PAD boundaries",
        "design_space": {
            "R_Rep_Load": r_values,
            "nfin_REP": nfin_rep_values,
            "nfin_REP_BTM": nfin_rep_btm_values,
            "samples_per_wave": N_SAMPLES,
            "t_stop_ns": T_STOP * 1e9,
        },
        "initial_design_variables": {
            "R_Rep_Load": vars_before.get("R_Rep_Load"),
            "nfin_REP": vars_before.get("nfin_REP"),
            "nfin_REP_BTM": vars_before.get("nfin_REP_BTM"),
        },
        "best_point": best,
        "r_sensitivity": r_sensitivity,
        "all_results": results,
        "plot": str(OUT_PNG),
    }

    OUT_JSON.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"JSON -> {OUT_JSON}")
    print(f"PLOT -> {OUT_PNG}")
    if best:
        print(
            f"BEST -> R_Rep_Load={best['R_Rep_Load']}, nfin_REP={best['nfin_REP']}, nfin_REP_BTM={best['nfin_REP_BTM']}, "
            f"score={best['score']*1e3:.2f}mV, rep=[{best['TX_0_OUT_REP']['low']:+.4f}, {best['TX_0_OUT_REP']['high']:+.4f}]"
        )


if __name__ == "__main__":
    main()