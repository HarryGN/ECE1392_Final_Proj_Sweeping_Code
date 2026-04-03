from __future__ import annotations

import json
import math
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
GOLDEN_JSON = ROOT / "golden_set_result.json"
OUT_PNG = ROOT / "golden_s11_plot.png"

F_START = 1e8
F_STOP = 6e10


def safe_eval(ws, expr: str):
    try:
        return ws["evalstring"](expr)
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


def safe_float(ws, expr: str):
    v = safe_eval(ws, expr)
    if v is None:
        return None
    try:
        return float(v)
    except Exception:
        return None


def set_var(ws, name: str, value):
    safe_eval(ws, f'asiSetDesignVarVal(asiGetCurrentSession() "{name}" "{value}")')


def main():
    data = json.loads(GOLDEN_JSON.read_text(encoding="utf-8"))
    best = data["best_point"]

    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()

    safe_eval(
        ws,
        "asiChangeAnalysis(asiGetCurrentSession() ?name 'sp ?enable t ?start \"100M\" ?stop \"60G\" ?sweepType 'log ?dec 60)",
    )

    set_var(ws, "M_MAIN", int(best["M_Main"]))
    set_var(ws, "M_REP", int(best["M_Rep"]))
    set_var(ws, "M_MAIN_BTM", int(best["M_Main_BTM"]))
    set_var(ws, "M_REP_BTM", int(best["M_Rep_BTM"]))
    set_var(ws, "R_REP", int(best["R_Rep"]))

    safe_eval(ws, "asiGenerateNetlist(asiGetCurrentSession())")
    try:
        ws["asiNetlist"](sess)
    except Exception:
        pass
    ws["asiRunSimulation"](sess)

    freqs = np.logspace(math.log10(F_START), math.log10(F_STOP), 401)
    s11 = []
    for f in freqs:
        z = safe_complex(ws, f'value(v("/s11" ?result "sp") {f:.6e})')
        s11.append(z if z is not None else complex(np.nan, np.nan))

    s11 = np.array(s11, dtype=np.complex128)
    rl = 20 * np.log10(np.abs(s11))

    rl56 = safe_float(ws, 'db20(mag(value(v("/s11" ?result "sp") 5.6e10)))')

    plt.figure(figsize=(8.6, 5.1))
    plt.semilogx(freqs / 1e9, rl, lw=2.0, label="dB(S11)")
    plt.axhline(-10, ls=":", lw=1.1, label="-10 dB")
    plt.axvline(56, ls="--", lw=1.1, label="56 GHz")
    if rl56 is not None:
        plt.scatter([56], [rl56], s=30)

    plt.title("S11 Return Loss (Golden Best Point)")
    plt.xlabel("Frequency (GHz)")
    plt.ylabel("dB")
    plt.grid(True, which="both", alpha=0.3)
    plt.legend()
    plt.tight_layout()
    plt.savefig(OUT_PNG, dpi=180)
    plt.close()

    print(json.dumps({
        "out_png": str(OUT_PNG),
        "rl56_db": rl56,
        "worst_0p1_56g_db": float(np.nanmax(rl[np.where(freqs <= 56e9)])),
        "best_point": best,
    }, indent=2))


if __name__ == "__main__":
    main()
