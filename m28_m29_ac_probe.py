from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
OUT = ROOT / "m28_m29_ac_probe_result.json"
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


def to_json(x):
    if isinstance(x, (str, int, float, bool)) or x is None:
        return x
    if isinstance(x, dict):
        return {str(k): to_json(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [to_json(v) for v in x]
    return str(x)


def db20(c):
    if c is None:
        return None
    m = abs(c)
    if m <= 0:
        return -float("inf")
    return 20.0 * math.log10(m)


def interp(freqs, vals, f0):
    ok = np.isfinite(vals)
    if np.sum(ok) < 2:
        return None
    return float(np.interp(f0, freqs[ok], vals[ok]))


def set_var(ws, name: str, value: str):
    safe_eval(ws, f'asiSetDesignVarVal(asiGetCurrentSession() "{name}" "{value}")')


def run_ac(ws, sess):
    safe_eval(ws, "asiChangeAnalysis(asiGetCurrentSession() ?name 'ac ?enable t)")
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


def read_node(ws, node: str, f: float):
    v = safe_eval(ws, f'value(v("{node}" ?result "ac") {f:.6e})')
    return None if not is_ok(v) else v


def main():
    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()
    c0, c1 = discover_ctrl(ws)

    result = {
        "ctrl_vars": [c0, c1],
        "states": {},
        "comparison": {},
    }

    for label, v0, v1 in [("00", "0", "0"), ("11", "0.8", "0.8")]:
        set_var(ws, c0, v0)
        set_var(ws, c1, v1)
        run_ac(ws, sess)

        m28_raw = read_node(ws, "M28:g", F_28G)
        m29_raw = read_node(ws, "M29:g", F_28G)
        d_raw = read_node(ws, "D_Out", F_28G)
        db_raw = read_node(ws, "DB_Out", F_28G)
        p_raw = read_node(ws, "PORT0:p", F_28G)

        m28_c = sc(m28_raw)
        m29_c = sc(m29_raw)
        d_c = sc(d_raw)
        db_c = sc(db_raw)
        p_c = sc(p_raw)

        m28_db = db20(m28_c)
        m29_db = db20(m29_c)
        single_28 = db20(d_c / p_c) if (d_c is not None and p_c is not None and abs(p_c) > 0) else None
        diff_28 = db20((d_c - db_c) / p_c) if (d_c is not None and db_c is not None and p_c is not None and abs(p_c) > 0) else None

        # Curve-based gain at 28GHz via interpolation for robustness
        single_curve = []
        diff_curve = []
        for f in FREQS:
            d = sc(read_node(ws, "D_Out", float(f)))
            dbn = sc(read_node(ws, "DB_Out", float(f)))
            p = sc(read_node(ws, "PORT0:p", float(f)))
            if d is not None and p is not None and abs(p) > 0:
                mag = abs(d / p)
                single_curve.append(20.0 * math.log10(mag) if mag > 0 else np.nan)
            else:
                single_curve.append(np.nan)
            if d is not None and dbn is not None and p is not None and abs(p) > 0:
                mag = abs((d - dbn) / p)
                diff_curve.append(20.0 * math.log10(mag) if mag > 0 else np.nan)
            else:
                diff_curve.append(np.nan)

        result["states"][label] = {
            "ctrl": {c0: v0, c1: v1},
            "m28_g_ac_28g_raw": to_json(m28_raw),
            "m29_g_ac_28g_raw": to_json(m29_raw),
            "m28_g_ac_28g_db": m28_db,
            "m29_g_ac_28g_db": m29_db,
            "single_gain_28g_db_direct": single_28,
            "diff_gain_28g_db_direct": diff_28,
            "single_gain_28g_db": interp(FREQS, np.array(single_curve), F_28G),
            "diff_gain_28g_db": interp(FREQS, np.array(diff_curve), F_28G),
        }

    s00 = result["states"].get("00", {})
    s11 = result["states"].get("11", {})

    def delta(a, b):
        aa = sf(a)
        bb = sf(b)
        return None if (aa is None or bb is None) else bb - aa

    result["comparison"] = {
        "m28_g_28g_delta_db": delta(s00.get("m28_g_ac_28g_db"), s11.get("m28_g_ac_28g_db")),
        "m29_g_28g_delta_db": delta(s00.get("m29_g_ac_28g_db"), s11.get("m29_g_ac_28g_db")),
        "single_gain_28g_delta_db": delta(s00.get("single_gain_28g_db"), s11.get("single_gain_28g_db")),
        "diff_gain_28g_delta_db": delta(s00.get("diff_gain_28g_db"), s11.get("diff_gain_28g_db")),
        "single_gain_28g_ctrl00_db": s00.get("single_gain_28g_db"),
        "single_gain_28g_ctrl11_db": s11.get("single_gain_28g_db"),
        "diff_gain_28g_ctrl00_db": s00.get("diff_gain_28g_db"),
        "diff_gain_28g_ctrl11_db": s11.get("diff_gain_28g_db"),
    }

    print(json.dumps(result["states"], indent=2))
    print(json.dumps(result["comparison"], indent=2))

    OUT.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"Saved -> {OUT}")


if __name__ == "__main__":
    main()
