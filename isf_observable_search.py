from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
OUT = ROOT / "isf_observable_search.json"


PAIRS = [
    ("D_Out", "DB_Out"),
    ("OUT_PAD", "OUT_REP"),
    ("Vin_ILEQ0", "Vrep_ILEQ0"),
    ("Vin_ILEQ1", "Vrep_ILEQ1"),
    ("Vin_ILEQ", "Vrep_ILEQ"),
    ("Va", "Vb"),
    ("Vc", "Vd"),
]

TAU_PS = [-20, -10, 0, 10, 20]
VOS_MV = [-50, -25, 0, 25, 50]
T_NS = [0.2, 0.4, 0.6, 0.8, 1.0]


def E(ws, expr):
    try:
        return ws["evalstring"](expr)
    except Exception:
        return None


def set_var(ws, n: str, v: str):
    E(ws, f'asiSetDesignVarVal(asiGetCurrentSession() "{n}" "{v}")')


def run_tran(ws, sess):
    E(ws, "asiChangeAnalysis(asiGetCurrentSession() ?name 'tran ?enable t)")
    E(ws, "asiGenerateNetlist(asiGetCurrentSession())")
    try:
        ws["asiNetlist"](sess)
    except Exception:
        pass
    ws["asiRunSimulation"](sess)


def read_v(ws, node: str, t: float):
    r = E(ws, f'value(v("{node}" ?result "tran") {t:.6e})')
    try:
        return float(str(r))
    except Exception:
        return None


def main():
    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()

    rows = []

    for tau_ps in TAU_PS:
        set_var(ws, "tau", f"{tau_ps*1e-12:.6e}")
        for vos_mv in VOS_MV:
            set_var(ws, "V_os", f"{vos_mv*1e-3:.6e}")
            run_tran(ws, sess)

            for t_ns in T_NS:
                t = t_ns * 1e-9
                rec = {
                    "tau_ps": tau_ps,
                    "vos_mv": vos_mv,
                    "t_ns": t_ns,
                    "pairs": {},
                }
                for a, b in PAIRS:
                    va = read_v(ws, a, t)
                    vb = read_v(ws, b, t)
                    if va is None or vb is None:
                        continue
                    rec["pairs"][f"{a}-{b}"] = va - vb
                rows.append(rec)
                print(f"tau={tau_ps:+4d}ps vos={vos_mv:+5.0f}mV t={t_ns:3.1f}ns -> {len(rec['pairs'])} pairs")

    # aggregate sensitivity: for each pair/tau/t compute span over vos
    sens = {}
    for pair in [f"{a}-{b}" for a, b in PAIRS]:
        sens[pair] = {}
        for tau_ps in TAU_PS:
            for t_ns in T_NS:
                vals = []
                for r in rows:
                    if r["tau_ps"] == tau_ps and abs(r["t_ns"] - t_ns) < 1e-12:
                        if pair in r["pairs"]:
                            vals.append(r["pairs"][pair])
                if len(vals) >= 2:
                    span = float(max(vals) - min(vals))
                    key = f"tau{tau_ps:+d}_t{t_ns:.1f}ns"
                    sens[pair][key] = span

    best = None
    for pair, d in sens.items():
        if not d:
            continue
        k = max(d, key=lambda kk: d[kk])
        span = d[k]
        if best is None or span > best["span"]:
            best = {"pair": pair, "point": k, "span": span}

    result = {
        "rows_count": len(rows),
        "sensitivity": sens,
        "best": best,
    }
    OUT.write_text(json.dumps(result, indent=2), encoding="utf-8")

    print("\n=== BEST OBSERVABLE ===")
    print(best)
    print(f"Result -> {OUT}")


if __name__ == "__main__":
    main()
