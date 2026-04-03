from __future__ import annotations

import json
import math
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
OUT_JSON = ROOT / "ac_compare_dout_ac_result.json"
OUT_PLOT = ROOT / "ac_compare_dout_ac_1g_50g.png"

F_START = 1e9
F_STOP = 5e10
NPTS = 401


def safe_eval(ws, expr: str):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"__error__": str(ex), "__expr__": expr}


def is_ok(v):
    return not isinstance(v, dict)


def set_var(ws, name: str, value):
    safe_eval(ws, f'asiSetDesignVarVal(asiGetCurrentSession() "{name}" "{value}")')


def run_sim(ws, sess):
    safe_eval(ws, "asiGenerateNetlist(asiGetCurrentSession())")
    try:
        ws["asiNetlist"](sess)
    except Exception:
        pass
    ws["asiRunSimulation"](sess)


def discover_ctrl_names(ws):
    raw = safe_eval(ws, "asiGetDesignVarList(asiGetCurrentSession())")
    names = set()
    if isinstance(raw, list):
        for p in raw:
            if isinstance(p, (list, tuple)) and len(p) > 0:
                names.add(str(p[0]))
    c0 = "V_CTRL0" if "V_CTRL0" in names else "ctrl0"
    c1 = "V_CTRL1" if "V_CTRL1" in names else "ctrl1"
    return c0, c1, sorted(names)


def configure_ac(ws):
    exprs = [
        "asiChangeAnalysis(asiGetCurrentSession() ?name 'ac ?enable t ?start \"1G\" ?stop \"50G\" ?sweepType 'log ?dec 100)",
        "asiChangeAnalysis(asiGetCurrentSession() ?name 'ac ?enable t ?start \"1G\" ?stop \"50G\")",
        "asiChangeAnalysis(asiGetCurrentSession() ?name 'ac ?enable t)",
    ]
    logs = []
    used = None
    for e in exprs:
        r = safe_eval(ws, e)
        ok = is_ok(r)
        logs.append({"expr": e, "ok": ok, "ret": str(r)})
        if ok and used is None:
            used = e
    return used, logs


def discover_nodes_from_tran(ws):
    out = safe_eval(ws, 'outputs(?map nil ?result "tran")')
    if not isinstance(out, list):
        return []
    return [str(x) for x in out]


def pick_diff_nodes(nodes):
    nset = {n.lower(): n for n in nodes}
    # Prefer exact current names found previously.
    d_candidates = ["D_Out", "D_out", "d_out", "/D_out", "/d_out"]
    b_candidates = ["DB_Out", "DB_out", "db_out", "/DB_out", "/db_out"]

    d_pick = None
    b_pick = None
    for d in d_candidates:
        key = d.lower().strip("/")
        if key in nset:
            d_pick = nset[key]
            break
    for b in b_candidates:
        key = b.lower().strip("/")
        if key in nset:
            b_pick = nset[key]
            break
    return d_pick, b_pick


def gain_total_at(ws, d_node: str, b_node: str, f_hz: float):
    exprs = [
        f'db20(mag(value(v("{d_node}" ?result "ac") {f_hz:.6e})-value(v("{b_node}" ?result "ac") {f_hz:.6e})))',
        f'db20(mag(value(v("/{d_node}" ?result "ac") {f_hz:.6e})-value(v("/{b_node}" ?result "ac") {f_hz:.6e})))',
        f'db20(mag(value(v("{d_node}" ?result "sp") {f_hz:.6e})-value(v("{b_node}" ?result "sp") {f_hz:.6e})))',
    ]
    for e in exprs:
        r = safe_eval(ws, e)
        if isinstance(r, dict) or r is None:
            continue
        try:
            return float(r), e
        except Exception:
            pass
    return None, None


def sample_curve(ws, d_node: str, b_node: str):
    freqs = np.logspace(math.log10(F_START), math.log10(F_STOP), NPTS)
    vals = []
    expr_used = None
    for f in freqs:
        v, e = gain_total_at(ws, d_node, b_node, f)
        if e is not None:
            expr_used = e
        vals.append(np.nan if v is None else v)
    return freqs, np.array(vals, dtype=float), expr_used


def interp(freqs, vals, f0):
    ok = np.isfinite(vals)
    if np.sum(ok) < 2:
        return None
    return float(np.interp(f0, freqs[ok], vals[ok]))


def main():
    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()

    c0, c1, all_dvars = discover_ctrl_names(ws)
    ac_expr, ac_logs = configure_ac(ws)

    run_sim(ws, sess)
    tran_nodes = discover_nodes_from_tran(ws)
    d_node, b_node = pick_diff_nodes(tran_nodes)

    payload = {
        "design_vars": all_dvars,
        "control_vars": [c0, c1],
        "ac_config": {"used": ac_expr, "logs": ac_logs},
        "tran_nodes_count": len(tran_nodes),
        "picked_nodes": {"D": d_node, "DB": b_node},
    }

    if d_node is None or b_node is None:
        payload["status"] = "STOP"
        payload["message"] = "Could not locate D_Out/DB_Out nodes in available outputs."
        OUT_JSON.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print(json.dumps(payload, indent=2))
        return

    curves = []
    expr_used = None
    plt.figure(figsize=(8.6, 5.2))
    for label, v0, v1 in [("00", "0", "0"), ("11", "0.8", "0.8")]:
        set_var(ws, c0, v0)
        set_var(ws, c1, v1)
        run_sim(ws, sess)
        f, y, e = sample_curve(ws, d_node, b_node)
        if e is not None:
            expr_used = e
        g1 = interp(f, y, 1e9)
        g28 = interp(f, y, 28e9)
        curves.append({"ctrl": label, "gain_1g_db": g1, "gain_28g_db": g28})
        plt.semilogx(f / 1e9, y, lw=2.0, label=f"ctrl {label}")

    r00 = next((x for x in curves if x["ctrl"] == "00"), None)
    r11 = next((x for x in curves if x["ctrl"] == "11"), None)
    delta28 = None
    if r00 and r11 and r00["gain_28g_db"] is not None and r11["gain_28g_db"] is not None:
        delta28 = r11["gain_28g_db"] - r00["gain_28g_db"]

    plt.axvline(28.0, ls="--", lw=1.0, label="28 GHz")
    plt.title("Gain_Total at D_Out-DB_Out (1-50GHz)")
    plt.xlabel("Frequency (GHz)")
    plt.ylabel("Gain (dB)")
    plt.grid(True, which="both", alpha=0.3)
    plt.legend()
    plt.tight_layout()
    plt.savefig(OUT_PLOT, dpi=180)
    plt.close()

    payload["status"] = "OK"
    payload["gain_total_expr_used"] = expr_used
    payload["curves"] = curves
    payload["delta_28g_db_ctrl11_minus_ctrl00"] = delta28
    payload["phase2_success_vs_4p2db"] = bool(delta28 is not None and delta28 >= 4.2)
    payload["plot"] = str(OUT_PLOT)

    OUT_JSON.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps(payload, indent=2))


if __name__ == "__main__":
    main()
