"""Flatten 后验证脚本 — OP 秒回传 + AC 差分增益对比

步骤:
  1. OP 读取 (DC): ctrl=00 / ctrl=11 下 M9<0> vgs / gm / region
  2. AC 扫描 1-60GHz: D_Out 和 DB_Out
  3. 差分增益 = |D_Out - DB_Out| / PORT0:p
  4. 绘图 + 汇报 28GHz 处 ctrl11 vs ctrl00 的提升量
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from skillbridge import Workspace

ROOT     = Path(r"d:/ECE1392/Final_Proj")
OUT_JSON = ROOT / "flatten_verify_result.json"
OUT_PLOT = ROOT / "flatten_verify_ac_1g_60g.png"

F_START = 1e9
F_STOP  = 6e10
NPTS    = 301   # log-spaced
F_28G   = 2.8e10

# ── helpers ──────────────────────────────────────────────────────────────────

def safe_eval(ws, expr: str):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"__error__": str(ex)}


def to_json(x):
    if isinstance(x, (str, int, float, bool)) or x is None:
        return x
    if isinstance(x, dict):
        return {str(k): to_json(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [to_json(v) for v in x]
    return str(x)


def is_ok(v):
    return not isinstance(v, dict)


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
    names: set[str] = set()
    if isinstance(raw, list):
        for p in raw:
            if isinstance(p, (list, tuple)) and p:
                names.add(str(p[0]))
    c0 = "V_CTRL0" if "V_CTRL0" in names else "ctrl0"
    c1 = "V_CTRL1" if "V_CTRL1" in names else "ctrl1"
    return c0, c1


# ── OP 读取 ───────────────────────────────────────────────────────────────────

def read_m9_op(ws) -> dict:
    # 双反斜杠: Python "M9\\\\<0\\\\>" → SKILL 字符串 M9\\<0\\> → 查询 M9\<0\>
    # 但 OP() 函数用 "/" 前缀路径, 不用转义:
    rec = {}
    for dev in ["/M9<0>", "/M9<1>", "/M16<0>", "/M16<1>"]:
        rec[dev] = {
            "region": to_json(safe_eval(ws, f'OP("{dev}" "region")')),
            "vgs":    to_json(safe_eval(ws, f'OP("{dev}" "vgs")')),
            "gm":     to_json(safe_eval(ws, f'OP("{dev}" "gm")')),
            "id":     to_json(safe_eval(ws, f'OP("{dev}" "id")')),
        }
    return rec


# ── AC 扫频 ──────────────────────────────────────────────────────────────────
# M9 gate node name in AC result set uses backslash-escaped brackets.
# In Python, to produce the SKILL string  v("M9\\<0\\>:g" ...)
# we need: f'v("M9\\\\<0\\\\>:g" ...)'  — four-backslash rule.
FREQS = np.logspace(math.log10(F_START), math.log10(F_STOP), NPTS)


def safe_complex(ws, expr: str):
    v = safe_eval(ws, expr)
    if not is_ok(v):
        return None
    try:
        return complex(str(v).replace(" ", ""))
    except Exception:
        return None


def safe_float(ws, expr: str):
    v = safe_eval(ws, expr)
    if not is_ok(v):
        return None
    try:
        return float(v)
    except Exception:
        return None


def scan_ac(ws) -> dict:
    """返回各节点在每个频率点的复数值 (PORT0:p, D_Out, DB_Out, M9<0>:g)"""
    d_vals   = []
    db_vals  = []
    m9g_vals = []
    port_vals = []

    for f in FREQS:
        d   = safe_complex(ws, f'value(v("D_Out"  ?result "ac") {f:.6e})')
        db  = safe_complex(ws, f'value(v("DB_Out" ?result "ac") {f:.6e})')
        # M9 gate: double-backslash needed
        m9g = safe_complex(ws, f'value(v("M9\\\\<0\\\\>:g" ?result "ac") {f:.6e})')
        prt = safe_complex(ws, f'value(v("PORT0:p" ?result "ac") {f:.6e})')

        d_vals.append(d)
        db_vals.append(db)
        m9g_vals.append(m9g)
        port_vals.append(prt)

    return {
        "D_Out":    d_vals,
        "DB_Out":   db_vals,
        "M9_0_g":   m9g_vals,
        "PORT0_p":  port_vals,
    }


def to_db20(c):
    if c is None:
        return np.nan
    m = abs(c)
    if m <= 0:
        return -np.inf
    return 20 * math.log10(m)


def compute_gains(scan: dict, port_ref: list) -> dict:
    """差分增益 (D_Out-DB_Out)/PORT0:p 和单端 D_Out/PORT0:p, 单位 dB20."""
    diff_db   = []
    single_db = []
    m9g_db    = []

    for i, f in enumerate(FREQS):
        d   = scan["D_Out"][i]
        db  = scan["DB_Out"][i]
        m9  = scan["M9_0_g"][i]
        prt = port_ref[i]

        if d is not None and db is not None:
            diff_db.append(to_db20(d - db))
        else:
            diff_db.append(np.nan)

        if d is not None and prt and abs(prt) > 0:
            single_db.append(to_db20(d / prt))
        else:
            single_db.append(np.nan)

        m9g_db.append(to_db20(m9) if m9 is not None else np.nan)

    return {
        "diff_db":   np.array(diff_db),
        "single_db": np.array(single_db),
        "m9g_db":    np.array(m9g_db),
    }


def interp_at(freqs, vals, f0):
    ok = np.isfinite(vals)
    if np.sum(ok) < 2:
        return None
    return float(np.interp(f0, freqs[ok], vals[ok]))


# ── main ─────────────────────────────────────────────────────────────────────

def main():
    ws   = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()
    c0, c1 = discover_ctrl(ws)
    print(f"Control vars: {c0}, {c1}")

    results = {
        "ctrl_vars": [c0, c1],
        "op_check": {},
        "ac_results": {},
        "verdict": {},
    }

    fig, axes = plt.subplots(1, 2, figsize=(14, 5.5))

    for label, v0, v1 in [("00", "0", "0"), ("11", "0.8", "0.8")]:
        print(f"\n--- ctrl={label} ({c0}={v0}, {c1}={v1}) ---")
        set_var(ws, c0, v0)
        set_var(ws, c1, v1)

        # Step 1: DC OP (via dcOpInfo — run tran first)
        run_sim(ws, sess, "tran")
        op = read_m9_op(ws)
        results["op_check"][label] = op

        m9_vgs = op.get("/M9<0>", {}).get("vgs")
        m9_rgn = op.get("/M9<0>", {}).get("region")
        print(f"  M9<0> vgs={m9_vgs}  region={m9_rgn}")

        # Step 2: AC scan
        run_sim(ws, sess, "ac")

        # Snapshot PORT0:p at each freq first (reference)
        port_snap = []
        for f in FREQS:
            p = safe_complex(ws, f'value(v("PORT0:p" ?result "ac") {f:.6e})')
            port_snap.append(p)

        scan = scan_ac(ws)
        gains = compute_gains(scan, port_snap)

        # Store key freq points
        diff_28  = interp_at(FREQS, gains["diff_db"],   F_28G)
        diff_1   = interp_at(FREQS, gains["diff_db"],   1e9)
        single_28 = interp_at(FREQS, gains["single_db"], F_28G)
        m9g_28   = interp_at(FREQS, gains["m9g_db"],    F_28G)

        print(f"  AC: D_Out-DB_Out@28GHz = {diff_28} dB  (1GHz = {diff_1} dB)")
        print(f"  M9 gate @28GHz = {m9g_28} dB")

        results["ac_results"][label] = {
            "op_m9_0": op.get("/M9<0>"),
            "diff_gain_28g_db":   diff_28,
            "diff_gain_1g_db":    diff_1,
            "single_gain_28g_db": single_28,
            "m9_gate_28g_db":     m9g_28,
            # Sample AC values at 28GHz
            "D_Out_ac_28g": to_json(scan["D_Out"][np.argmin(np.abs(FREQS - F_28G))]),
            "DB_Out_ac_28g": to_json(scan["DB_Out"][np.argmin(np.abs(FREQS - F_28G))]),
        }

        # Plot
        f_ghz = FREQS / 1e9
        ax = axes[0]
        ax.semilogx(f_ghz, gains["diff_db"],   lw=2, label=f"ctrl {label} (diff)")
        ax = axes[1]
        ax.semilogx(f_ghz, gains["single_db"], lw=2, label=f"ctrl {label} (D_Out)")

    # Compute delta
    r00 = results["ac_results"].get("00", {})
    r11 = results["ac_results"].get("11", {})

    def sf(v):
        try: return float(v)
        except Exception: return None

    d28_00    = sf(r00.get("diff_gain_28g_db"))
    d28_11    = sf(r11.get("diff_gain_28g_db"))
    s28_00    = sf(r00.get("single_gain_28g_db"))
    s28_11    = sf(r11.get("single_gain_28g_db"))

    diff_delta  = None if (d28_00 is None or d28_11 is None) else d28_11 - d28_00
    single_delta = None if (s28_00 is None or s28_11 is None) else s28_11 - s28_00

    vgs_00 = sf(r00.get("op_m9_0", {}).get("vgs"))
    vgs_11 = sf(r11.get("op_m9_0", {}).get("vgs"))

    # OP verdict
    if vgs_00 is not None and vgs_11 is not None:
        if abs(vgs_11 - vgs_00) > 0.05:
            op_verdict = f"✓ VGS JUMP: {vgs_00:.4f}V → {vgs_11:.4f}V (Δ={vgs_11-vgs_00:.4f}V) — wiring is connected!"
        else:
            op_verdict = f"✗ NO VGS CHANGE: ctrl=00:{vgs_00:.4f}V vs ctrl=11:{vgs_11:.4f}V (Δ<50mV) — still not connected"
    else:
        op_verdict = f"UNKNOWN: vgs_00={vgs_00}, vgs_11={vgs_11}"

    # Gain verdict
    if diff_delta is not None:
        if abs(diff_delta) >= 3.5:
            gain_verdict = f"★ 4.2dB MOMENT: differential gain delta = {diff_delta:+.2f} dB at 28GHz ← TARGET HIT!"
        elif abs(diff_delta) > 0.5:
            gain_verdict = f"PARTIAL: delta = {diff_delta:+.2f} dB at 28GHz (target = +4.2 dB)"
        else:
            gain_verdict = f"FAIL: diff gain delta = {diff_delta:+.2f} dB — essentially 0 (ILEQ still inactive)"
    else:
        gain_verdict = f"UNKNOWN: could not compute differential gain delta"

    results["verdict"] = {
        "vgs_ctrl00": vgs_00,
        "vgs_ctrl11": vgs_11,
        "vgs_delta": None if (vgs_00 is None or vgs_11 is None) else vgs_11 - vgs_00,
        "op_verdict": op_verdict,
        "diff_gain_00_28g_db":  d28_00,
        "diff_gain_11_28g_db":  d28_11,
        "diff_gain_delta_db":   diff_delta,
        "single_gain_00_28g_db": s28_00,
        "single_gain_11_28g_db": s28_11,
        "single_gain_delta_db":  single_delta,
        "gain_verdict": gain_verdict,
    }

    print("\n=== VERDICT ===")
    print(f"  OP:   {op_verdict}")
    print(f"  GAIN: {gain_verdict}")

    # Finalize plots
    for ax, title in zip(axes, ["Differential Gain (D_Out - DB_Out)", "Single-Ended Gain (D_Out)"]):
        ax.axvline(28.0, ls="--", lw=1.2, color="gray", label="28 GHz")
        ax.set_title(title)
        ax.set_xlabel("Frequency (GHz)")
        ax.set_ylabel("Gain (dB)")
        ax.grid(True, which="both", alpha=0.3)
        ax.legend(fontsize=9)

    plt.suptitle("Flatten Verify: ctrl=00 vs ctrl=11 | 1-60GHz AC", fontsize=11)
    plt.tight_layout()
    plt.savefig(OUT_PLOT, dpi=180)
    plt.close()

    OUT_JSON.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"\nPlot → {OUT_PLOT}")
    print(f"JSON → {OUT_JSON}")


if __name__ == "__main__":
    main()
        # Plot
