from __future__ import annotations

import json
import math
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
OUT_JSON = ROOT / "sp_nfin_mrep_sweep_60g_result.json"
OUT_RL = ROOT / "best_s11_rectangular_60g.png"
OUT_SMITH = ROOT / "best_main_replica_smith_60g.png"

M_REP_SWEEP = [4, 6, 8, 10]
NFIN_SWEEP = [2, 4, 6]
F_START = 1e8
F_STOP = 6e10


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


def safe_complex(ws, expr: str):
    v = safe_eval(ws, expr)
    if v is None:
        return None
    try:
        return complex(v)
    except Exception:
        s = str(v).replace(" ", "")
        try:
            return complex(s)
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


def read_design_vars(ws):
    raw = safe_eval(ws, "asiGetDesignVarList(asiGetCurrentSession())")
    out = {}
    if not raw:
        return out
    for p in raw:
        if isinstance(p, (list, tuple)) and len(p) >= 2:
            out[str(p[0])] = str(p[1])
    return out


def pick_nfin_name(var_names: list[str]):
    for n in var_names:
        if n.lower() == "nfin":
            return n
    for n in var_names:
        if "nfin" in n.lower():
            return n
    return "Nfin"


def main():
    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()

    # Run SP from 100MHz to 60GHz as requested.
    safe_eval(
        ws,
        "asiChangeAnalysis(asiGetCurrentSession() ?name 'sp ?enable t ?start \"100M\" ?stop \"60G\" ?sweepType 'log ?dec 60)",
    )

    dvars = read_design_vars(ws)
    nfin_name = pick_nfin_name(sorted(dvars.keys()))

    rows = []
    for m_rep in M_REP_SWEEP:
        for nfin in NFIN_SWEEP:
            set_var(ws, "M_REP", m_rep)
            set_var(ws, nfin_name, nfin)

            force_renetlist(ws, sess)
            ws["asiRunSimulation"](sess)

            rl28 = safe_float(ws, 'db20(mag(value(v("/s11" ?result "sp") 2.8e10)))')
            gd28 = safe_float(ws, 'value(groupDelay(v("/s11" ?result "sp")) 2.8e10)')
            if rl28 is None:
                continue
            rows.append(
                {
                    "M_REP": m_rep,
                    "Nfin_name": nfin_name,
                    "Nfin": nfin,
                    "rl28_db": rl28,
                    "gd28_s": gd28,
                }
            )

    if not rows:
        raise RuntimeError("No valid SP points produced for M_REP/Nfin sweep.")

    # Best by most negative RL@28GHz, then smallest |group delay|.
    rows_sorted = sorted(rows, key=lambda r: (r["rl28_db"], abs(r["gd28_s"]) if r["gd28_s"] is not None else 1e99))
    best = rows_sorted[0]

    # Re-run best point for plotting.
    set_var(ws, "M_REP", int(best["M_REP"]))
    set_var(ws, best["Nfin_name"], int(best["Nfin"]))
    force_renetlist(ws, sess)
    ws["asiRunSimulation"](sess)

    freqs = np.logspace(math.log10(F_START), math.log10(F_STOP), 401)
    s11 = []
    s22 = []
    for f in freqs:
        z11 = safe_complex(ws, f'value(v("/s11" ?result "sp") {f:.6e})')
        z22 = safe_complex(ws, f'value(v("/s22" ?result "sp") {f:.6e})')
        s11.append(z11 if z11 is not None else complex(np.nan, np.nan))
        s22.append(z22 if z22 is not None else complex(np.nan, np.nan))

    s11 = np.array(s11, dtype=np.complex128)
    s22 = np.array(s22, dtype=np.complex128)

    rl = 20.0 * np.log10(np.abs(s11))

    # Rectangular plot dB(S11).
    plt.figure(figsize=(8, 4.8))
    plt.semilogx(freqs / 1e9, rl, lw=1.8, label="dB(S11)")
    plt.axvline(28.0, ls="--", lw=1.0, label="28 GHz")
    plt.xlabel("Frequency (GHz)")
    plt.ylabel("Return Loss dB")
    plt.title("Best Sizing dB(S11): 100MHz to 60GHz")
    plt.grid(True, which="both", alpha=0.3)
    plt.legend()
    plt.tight_layout()
    plt.savefig(OUT_RL, dpi=180)
    plt.close()

    # Smith-like chart comparing Main/Replica traces where available.
    plt.figure(figsize=(6.3, 6.3))
    th = np.linspace(0, 2 * np.pi, 500)
    plt.plot(np.cos(th), np.sin(th), "k-", lw=0.9, alpha=0.6)

    plt.plot(s11.real, s11.imag, lw=1.6, label="Main: S11")
    have_s22 = np.isfinite(s22.real).any() and np.isfinite(s22.imag).any()
    if have_s22:
        plt.plot(s22.real, s22.imag, lw=1.4, label="Replica: S22")

    idx_28 = int(np.nanargmin(np.abs(freqs - 28e9)))
    plt.scatter([s11.real[idx_28]], [s11.imag[idx_28]], s=28)

    plt.gca().set_aspect("equal", "box")
    plt.xlim(-1.1, 1.1)
    plt.ylim(-1.1, 1.1)
    plt.xlabel("Re{S}")
    plt.ylabel("Im{S}")
    t = "Smith-like Main/Replica (Best Sizing)"
    if not have_s22:
        t += " [Replica trace unavailable as S22]"
    plt.title(t)
    plt.grid(True, alpha=0.3)
    plt.legend(loc="upper right")
    plt.tight_layout()
    plt.savefig(OUT_SMITH, dpi=180)
    plt.close()

    # Try Cadence hardcopy/saveGraph export (best-effort).
    hardcopy_ok = False
    savegraph_ok = False
    out_smith_unix = str(OUT_SMITH).replace("\\", "/")
    hc_expr = f'hardcopy(hiGetCurrentWindow() "{out_smith_unix}")'
    sg_expr = f'saveGraph(hiGetCurrentWindow() "{out_smith_unix}")'
    if safe_eval(ws, hc_expr) is not None:
        hardcopy_ok = True
    if safe_eval(ws, sg_expr) is not None:
        savegraph_ok = True

    payload = {
        "task": "Frequency-domain sizing sweep for M_REP and Nfin",
        "sweep": {
            "M_REP": M_REP_SWEEP,
            "Nfin": NFIN_SWEEP,
            "Nfin_variable_name_used": nfin_name,
            "sp_range_hz": [F_START, F_STOP],
        },
        "best": best,
        "all_rows": rows_sorted,
        "exports": {
            "rectangular_plot": str(OUT_RL),
            "smith_plot": str(OUT_SMITH),
            "hardcopy_ok": hardcopy_ok,
            "saveGraph_ok": savegraph_ok,
            "replica_trace_available_as_s22": bool(have_s22),
        },
    }

    OUT_JSON.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps({
        "best": best,
        "files": {
            "json": str(OUT_JSON),
            "rectangular": str(OUT_RL),
            "smith": str(OUT_SMITH),
        },
        "hardcopy_ok": hardcopy_ok,
        "saveGraph_ok": savegraph_ok,
        "replica_trace_available_as_s22": bool(have_s22),
    }, indent=2))


if __name__ == "__main__":
    main()
