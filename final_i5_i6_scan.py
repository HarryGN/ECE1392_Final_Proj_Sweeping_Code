from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
OUT = ROOT / "final_i5_i6_scan_result.json"
F_28G = 2.8e10
F_START = 1e9
F_STOP = 6e10
NPTS = 201
FREQS = np.logspace(math.log10(F_START), math.log10(F_STOP), NPTS)


def safe_eval(ws, expr: str):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"__error__": str(ex), "__expr__": expr}


def is_ok(v):
    return not isinstance(v, dict)


def to_json(x):
    if isinstance(x, (str, int, float, bool)) or x is None:
        return x
    if isinstance(x, dict):
        return {str(k): to_json(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [to_json(v) for v in x]
    return str(x)


def sf(v):
    try:
        return float(v)
    except Exception:
        return None


def sc(v):
    if v is None:
        return None
    try:
        return complex(str(v).replace(" ", ""))
    except Exception:
        return None


def set_var(ws, name: str, value: str):
    safe_eval(ws, f'asiSetDesignVarVal(asiGetCurrentSession() "{name}" "{value}")')


def run_sim(ws, sess, analysis: str):
    safe_eval(ws, f"asiChangeAnalysis(asiGetCurrentSession() ?name '{analysis} ?enable t)")
    safe_eval(ws, "asiGenerateNetlist(asiGetCurrentSession())")
    try:
        ws["asiNetlist"](sess)
    except Exception:
        pass
    ws["asiRunSimulation"](sess)


def discover_ctrl(ws):
    raw = safe_eval(ws, "asiGetDesignVarList(asiGetCurrentSession())")
    names = set()
    if isinstance(raw, list):
        for p in raw:
            if isinstance(p, (list, tuple)) and p:
                names.add(str(p[0]))
    c0 = "V_CTRL0" if "V_CTRL0" in names else "ctrl0"
    c1 = "V_CTRL1" if "V_CTRL1" in names else "ctrl1"
    return c0, c1


def db20(c):
    if c is None:
        return np.nan
    m = abs(c)
    if m <= 0:
        return -np.inf
    return 20.0 * math.log10(m)


def interp(freqs, vals, f0):
    ok = np.isfinite(vals)
    if np.sum(ok) < 2:
        return None
    return float(np.interp(f0, freqs[ok], vals[ok]))


def read_outputs(ws, result_name: str):
    raw = safe_eval(ws, f'outputs(?map nil ?result "{result_name}")')
    return raw if isinstance(raw, list) else []


def contains_any(s: str, keys: list[str]):
    sl = s.lower()
    return any(k in sl for k in keys)


def read_value(ws, node: str, result_name: str, x: float):
    expr = f'value(v("{node}" ?result "{result_name}") {x:.6e})'
    v = safe_eval(ws, expr)
    return None if not is_ok(v) else v


def find_candidates(out_list: list[str]):
    m0_gate = [n for n in out_list if contains_any(n, ["i5", "i6"]) and n.lower().endswith(".m0:g")]
    m9_gate = [n for n in out_list if contains_any(n, ["i5", "i6"]) and n.lower().endswith(".m9:g")]
    # fallback global nodes
    if not m0_gate:
        m0_gate = [n for n in out_list if n.lower().endswith(".m0:g")][:6]
    if not m9_gate:
        m9_gate = [n for n in out_list if n.lower().endswith(".m9:g")][:6]
    return m0_gate, m9_gate


def main():
    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()
    c0, c1 = discover_ctrl(ws)

    result = {
        "ctrl_vars": [c0, c1],
        "discovery": {},
        "states": {},
        "traffic_lights": {},
    }

    # Build fresh results for discovery
    set_var(ws, c0, "0")
    set_var(ws, c1, "0")
    run_sim(ws, sess, "tran")
    run_sim(ws, sess, "ac")

    tran_out = read_outputs(ws, "tran")
    ac_out = read_outputs(ws, "ac")

    m0_tran, m9_tran = find_candidates(tran_out)
    m0_ac, m9_ac = find_candidates(ac_out)

    result["discovery"] = {
        "tran_hits_m0_gate": m0_tran,
        "tran_hits_m9_gate": m9_tran,
        "ac_hits_m0_gate": m0_ac,
        "ac_hits_m9_gate": m9_ac,
    }

    for label, v0, v1 in [("00", "0", "0"), ("11", "0.8", "0.8")]:
        set_var(ws, c0, v0)
        set_var(ws, c1, v1)

        run_sim(ws, sess, "tran")
        run_sim(ws, sess, "ac")

        # Read candidate M0 gate DC values (at 1ns) for I5/I6
        m0_dc = {}
        for n in m0_tran:
            m0_dc[n] = to_json(read_value(ws, n, "tran", 1e-9))

        # Read candidate M9 gate AC values at 28GHz for I5/I6
        m9_ac_28 = {}
        for n in m9_ac:
            m9_ac_28[n] = to_json(read_value(ws, n, "ac", F_28G))

        # Also read global fallback M9<0>:g in case I5.M9:g not present
        for g in [r"M9\\<0\\>:g", r"M9\\<1\\>:g", "M9<0>:g", "M9<1>:g"]:
            val = read_value(ws, g, "ac", F_28G)
            if val is not None:
                m9_ac_28[g] = to_json(val)

        # Gain curves (single-ended and differential)
        g_single = []
        g_diff = []
        for f in FREQS:
            d = sc(read_value(ws, "D_Out", "ac", float(f)))
            db = sc(read_value(ws, "DB_Out", "ac", float(f)))
            p = sc(read_value(ws, "PORT0:p", "ac", float(f)))

            if d is not None and p is not None and abs(p) > 0:
                g_single.append(db20(d / p))
            else:
                g_single.append(np.nan)

            if d is not None and db is not None and p is not None and abs(p) > 0:
                g_diff.append(db20((d - db) / p))
            else:
                g_diff.append(np.nan)

        result["states"][label] = {
            "ctrl": {c0: v0, c1: v1},
            "m0_gate_dc_candidates": m0_dc,
            "m9_gate_ac_28g_candidates": m9_ac_28,
            "single_gain_28g_db": interp(FREQS, np.array(g_single), F_28G),
            "diff_gain_28g_db": interp(FREQS, np.array(g_diff), F_28G),
        }

    s00 = result["states"].get("00", {})
    s11 = result["states"].get("11", {})

    # Traffic light #1: I5/I6 M0 gate DC at ctrl11 should be 0.8V
    m0_11 = s11.get("m0_gate_dc_candidates", {})
    best_m0_name = None
    best_m0_v = None
    for k, v in m0_11.items():
        fv = sf(v)
        if fv is not None:
            best_m0_name = k
            best_m0_v = fv
            break

    m0_green = best_m0_v is not None and abs(best_m0_v - 0.8) <= 0.1

    # Traffic light #2: M9 gate AC at ctrl11 should be > -50 dB
    m9_11 = s11.get("m9_gate_ac_28g_candidates", {})
    best_m9_name = None
    best_m9_db = None
    for k, v in m9_11.items():
        c = sc(v)
        if c is not None:
            d = db20(c)
            if (best_m9_db is None) or (d > best_m9_db):
                best_m9_db = d
                best_m9_name = k

    m9_green = best_m9_db is not None and best_m9_db > -50.0

    diff_00 = sf(s00.get("diff_gain_28g_db"))
    diff_11 = sf(s11.get("diff_gain_28g_db"))
    delta_g = None if (diff_00 is None or diff_11 is None) else (diff_11 - diff_00)

    result["traffic_lights"] = {
        "m0_gate_probe": {
            "node": best_m0_name,
            "dc_ctrl11_v": best_m0_v,
            "target": "0.8V (+/-0.1V)",
            "green": m0_green,
            "message": "GREEN" if m0_green else "RED: if near 0V, reconnect control line",
        },
        "m9_gate_probe": {
            "node": best_m9_name,
            "ac_ctrl11_db": best_m9_db,
            "target": "> -50 dB",
            "green": m9_green,
            "message": "GREEN" if m9_green else "RED: if around -220 dB, path is blocked (1M resistor is not the primary fix)",
        },
        "harvest_28g": {
            "executed": bool(m0_green and m9_green),
            "diff_gain_00_28g_db": diff_00,
            "diff_gain_11_28g_db": diff_11,
            "delta_G_db": delta_g,
            "target": "+4.2 dB",
        },
    }

    print(json.dumps(result["traffic_lights"], indent=2))
    OUT.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"Saved -> {OUT}")


if __name__ == "__main__":
    main()
