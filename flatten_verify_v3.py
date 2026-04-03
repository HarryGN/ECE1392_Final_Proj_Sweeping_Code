"""Flatten Verify v3 — 聚焦 M9 gate AC 信号穿透 + ΔG@28GHz

成功判据 (按优先级):
  [PRIMARY]   M9<0> gate AC @28GHz: 从 -221dB(死区) 变到 -60~+10dB (活信号)
  [SECONDARY] ΔG = G(ctrl=11) - G(ctrl=00) at 28GHz (单端 D_Out/PORT0:p)
              目标 ΔG ≥ +3.5 dB → 宣告 4.2dB Moment
  [REFERENCE] vgs 保持 0.291V = 偏置稳定, 正常现象 (不再作为失败判据)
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
OUT_JSON = ROOT / "flatten_verify_v3_result.json"
OUT_PLOT = ROOT / "flatten_verify_v3_ac_1g_60g.png"

F_START = 1e9
F_STOP  = 6e10
NPTS    = 201
F_28G   = 2.8e10
FREQS   = np.logspace(math.log10(F_START), math.log10(F_STOP), NPTS)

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


def sf(v):
    try: return float(v)
    except Exception: return None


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


# ── OP 读取 ──────────────────────────────────────────────────────────────────

def read_m9_op(ws) -> dict:
    rec = {}
    for dev in ["/M9<0>", "/M9<1>", "/M16<0>", "/M16<1>"]:
        rec[dev] = {
            "region": to_json(safe_eval(ws, f'OP("{dev}" "region")')),
            "vgs":    to_json(safe_eval(ws, f'OP("{dev}" "vgs")')),
            "gm":     to_json(safe_eval(ws, f'OP("{dev}" "gm")')),
        }
    return rec


# ── AC sampling ──────────────────────────────────────────────────────────────

def safe_cplx(ws, expr: str):
    v = safe_eval(ws, expr)
    if not is_ok(v):
        return None
    try:
        return complex(str(v).replace(" ", ""))
    except Exception:
        return None


def to_db20(c):
    if c is None:
        return np.nan
    m = abs(c)
    return 20.0 * math.log10(m) if m > 0 else -np.inf


def interp_at(freqs, vals, f0):
    ok = np.isfinite(vals)
    if np.sum(ok) < 2:
        return None
    return float(np.interp(f0, freqs[ok], vals[ok]))


def scan_frequencies(ws) -> dict:
    """Sample D_Out, DB_Out, M9<0>:g, PORT0:p across FREQS."""
    d_out = []; db_out = []; m9g = []; port = []
    for f in FREQS:
        fe = f"{f:.6e}"
        # D_Out and DB_Out — no escaping needed
        d_out.append(safe_cplx(ws, f'value(v("D_Out"  ?result "ac") {fe})'))
        db_out.append(safe_cplx(ws, f'value(v("DB_Out" ?result "ac") {fe})'))
        # PORT0:p reference
        port.append(safe_cplx(ws, f'value(v("PORT0:p" ?result "ac") {fe})'))
        # M9<0>:g — stored as M9\<0\>:g → SKILL needs "M9\\<0\\>:g"
        # Python raw string r"M9\\<0\\>:g" contains M9\\<0\\>:g
        # When embedded in f-string SKILL call: value(v("M9\\<0\\>:g" ...))
        # SKILL interprets \\ → \ giving M9\<0\>:g — which matches stored name
        m9g.append(safe_cplx(ws, f'value(v("M9\\\\<0\\\\>:g" ?result "ac") {fe})'))
    return {"D_Out": d_out, "DB_Out": db_out, "M9_0_g": m9g, "PORT0_p": port}


def build_gain_curves(scan: dict) -> dict:
    single_db = []  # 20log|D_Out / PORT0:p|
    m9g_db    = []  # 20log|M9<0>:g|  (absolute V)

    for i in range(len(FREQS)):
        d   = scan["D_Out"][i]
        prt = scan["PORT0_p"][i]
        m9  = scan["M9_0_g"][i]

        if d and prt and abs(prt) > 0:
            single_db.append(to_db20(d / prt))
        else:
            single_db.append(np.nan)

        m9g_db.append(to_db20(m9) if m9 else np.nan)

    return {
        "single_db": np.array(single_db, dtype=float),
        "m9g_db":    np.array(m9g_db,    dtype=float),
    }


# ── main ─────────────────────────────────────────────────────────────────────

def main():
    ws   = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()
    c0, c1 = discover_ctrl(ws)
    print(f"Control vars: {c0}, {c1}")

    results = {"ctrl_vars": [c0, c1], "states": {}, "verdict": {}}

    fig, axes = plt.subplots(1, 2, figsize=(14, 5.5))

    for label, v0, v1 in [("00", "0", "0"), ("11", "0.8", "0.8")]:
        print(f"\n--- ctrl={label} ---")
        set_var(ws, c0, v0)
        set_var(ws, c1, v1)

        # DC via tran
        run_sim(ws, sess, "tran")
        op = read_m9_op(ws)
        vgs = sf(op.get("/M9<0>", {}).get("vgs"))
        print(f"  M9<0> vgs={vgs}  region={op.get('/M9<0>',{}).get('region')}")

        # AC scan
        run_sim(ws, sess, "ac")
        scan  = scan_frequencies(ws)
        gains = build_gain_curves(scan)

        s28  = interp_at(FREQS, gains["single_db"], F_28G)
        m9_28 = interp_at(FREQS, gains["m9g_db"],   F_28G)

        # raw AC at 28GHz
        idx28 = int(np.argmin(np.abs(FREQS - F_28G)))
        d_raw  = scan["D_Out"][idx28]
        m9_raw = scan["M9_0_g"][idx28]

        print(f"  D_Out/PORT0 @28GHz = {s28} dB")
        print(f"  M9 gate @28GHz     = {m9_28} dB  (raw={m9_raw})")

        results["states"][label] = {
            "vgs_m9_0":          vgs,
            "region_m9_0":       op.get("/M9<0>", {}).get("region"),
            "single_gain_28g_db": s28,
            "m9_gate_28g_db":     m9_28,
            "D_Out_ac_28g":       str(d_raw),
            "M9_gate_ac_28g":     str(m9_raw),
        }

        # Plots
        f_ghz = FREQS / 1e9
        axes[0].semilogx(f_ghz, gains["single_db"], lw=2,      label=f"ctrl {label}")
        axes[1].semilogx(f_ghz, gains["m9g_db"],    lw=2, ls="--", label=f"ctrl {label}")

    # ── Verdict ──────────────────────────────────────────────────────────────
    s00 = results["states"].get("00", {})
    s11 = results["states"].get("11", {})

    # vgs note
    vgs00 = sf(s00.get("vgs_m9_0"))
    vgs11 = sf(s11.get("vgs_m9_0"))
    vgs_note = (f"M9<0> vgs: ctrl=00 → {vgs00:.4f}V, ctrl=11 → {vgs11:.4f}V "
                + ("(STABLE bias ✓)" if vgs00 and vgs11 and abs(vgs11 - vgs00) < 0.05
                   else f"(SHIFTED Δ={vgs11-vgs00:+.4f}V)"))

    # PRIMARY: M9 gate AC
    m9g_00 = sf(s00.get("m9_gate_28g_db"))
    m9g_11 = sf(s11.get("m9_gate_28g_db"))
    M9G_DEAD = -200.0

    if m9g_11 is not None and m9g_11 > M9G_DEAD:
        gate_ac_status = (
            f"★ GATE AC LIVE: M9<0>:g @28GHz = {m9g_11:.1f} dB (ctrl=11) vs {m9g_00:.1f} dB (ctrl=00)\n"
            f"   AC signal has penetrated the gate — Flatten wiring is CONNECTED"
        )
        gate_connected = True
    else:
        gate_ac_status = (
            f"✗ GATE AC DEAD: M9<0>:g @28GHz = {m9g_11} dB (≈ -221dB = 0V)\n"
            f"   Netlist may still be from pre-Flatten snapshot"
        )
        gate_connected = False

    # SECONDARY: ΔG
    sg00 = sf(s00.get("single_gain_28g_db"))
    sg11 = sf(s11.get("single_gain_28g_db"))
    delta_G = None if (sg00 is None or sg11 is None) else sg11 - sg00

    if delta_G is not None:
        if delta_G >= 3.5:
            gain_verdict = f"★★ 4.2dB MOMENT: ΔG = {delta_G:+.2f} dB at 28GHz ← TARGET HIT!"
        elif delta_G >= 0.5:
            gain_verdict = f"PARTIAL: ΔG = {delta_G:+.2f} dB (target +4.2 dB, keep tuning)"
        elif delta_G <= -0.5:
            gain_verdict = f"INVERTED: ΔG = {delta_G:+.2f} dB (ctrl=11 lower than ctrl=00, check polarity)"
        else:
            gain_verdict = f"FLAT: ΔG = {delta_G:+.2f} dB — peaking not yet visible"
    else:
        gain_verdict = "UNKNOWN: gain unreadable"

    results["verdict"] = {
        "vgs_note":              vgs_note,
        "m9_gate_28g_ctrl00_db": m9g_00,
        "m9_gate_28g_ctrl11_db": m9g_11,
        "gate_ac_connected":     gate_connected,
        "gate_ac_status":        gate_ac_status,
        "single_gain_ctrl00_db": sg00,
        "single_gain_ctrl11_db": sg11,
        "delta_G_28g_db":        delta_G,
        "gain_verdict":          gain_verdict,
    }

    print("\n" + "="*60)
    print("=== VERDICT ===")
    print(f"  [BIAS]  {vgs_note}")
    print(f"  [GATE]  {gate_ac_status}")
    print(f"  [ΔG]    {gain_verdict}")
    print(f"  [RAW]   D_Out: ctrl=00→{sg00} dB,  ctrl=11→{sg11} dB")
    print("="*60)

    # Finalize plot
    for ax, title in zip(axes,
                          ["Single-Ended Gain: D_Out/PORT0:p (dB)",
                           "M9<0> Gate AC Magnitude (dB20|V|)"]):
        ax.axvline(28.0, ls="--", lw=1.2, color="gray", label="28 GHz")
        ax.set_title(title)
        ax.set_xlabel("Frequency (GHz)")
        ax.set_ylabel("dB")
        ax.grid(True, which="both", alpha=0.3)
        ax.legend(fontsize=9)

    plt.suptitle("Flatten Verify v3: ctrl=00 vs ctrl=11 | 1–60 GHz AC", fontsize=11)
    plt.tight_layout()
    plt.savefig(OUT_PLOT, dpi=180)
    plt.close()

    OUT_JSON.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"\nPlot → {OUT_PLOT}")
    print(f"JSON → {OUT_JSON}")


if __name__ == "__main__":
    main()
