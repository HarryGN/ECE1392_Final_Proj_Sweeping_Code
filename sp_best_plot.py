from __future__ import annotations

import json
import math
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
OUT_JSON = ROOT / "sp_best_result.json"
OUT_RL = ROOT / "best_s11_return_loss.png"
OUT_SMITH = ROOT / "best_s11_smith_like.png"

F_START_HZ = 1e8
F_STOP_HZ = 7e10
N_PTS = 401

M_MAIN_LIST = [10, 12, 15, 20]
M_REP_LIST = [1, 2, 3, 4]
R_REP_LIST = [700, 900, 1080, 1200, 1400]


def fnum(ws, expr: str):
    try:
        v = ws["evalstring"](expr)
    except Exception:
        return None
    if v is None:
        return None
    try:
        return float(v)
    except Exception:
        return None


def cval(ws, expr: str):
    v = ws["evalstring"](expr)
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


ws = Workspace.open(5055)
s = ws["asiGetCurrentSession"]()

# Ensure SP is enabled.
try:
    ws["evalstring"](
        "asiChangeAnalysis(asiGetCurrentSession() ?name 'sp ?enable t ?start \"100M\" ?stop \"70G\" ?sweepType 'log ?dec 50)"
    )
except Exception:
    pass

results = []
for mm in M_MAIN_LIST:
    for mr in M_REP_LIST:
        for rr in R_REP_LIST:
            ws["evalstring"](f'asiSetDesignVarVal(asiGetCurrentSession() "M_MAIN" "{mm}")')
            ws["evalstring"](f'asiSetDesignVarVal(asiGetCurrentSession() "M_REP" "{mr}")')
            ws["evalstring"](f'asiSetDesignVarVal(asiGetCurrentSession() "R_REP" "{rr}")')

            try:
                ws["asiNetlist"](s)
            except Exception:
                pass
            ws["asiRunSimulation"](s)

            rl28 = fnum(ws, 'db20(mag(value(v("/s11" ?result "sp") 2.8e10)))')
            gd28 = fnum(ws, 'value(groupDelay(v("/s11" ?result "sp")) 2.8e10)')
            i_main = fnum(ws, 'average(i("/V1/MINUS" ?result "tran"))')
            i_rep = fnum(ws, 'average(i("/V6/MINUS" ?result "tran"))')
            ratio = abs(i_main / i_rep) if (i_main is not None and i_rep not in (None, 0.0)) else None

            vpp_res = fnum(ws, 'peakToPeak(v("/OUT_PAD" ?result "tran")-v("/OUT_REP" ?result "tran"))')
            if vpp_res is None:
                vpp_res = fnum(ws, 'peakToPeak(v("/net1" ?result "tran")-v("/net2" ?result "tran"))')

            if None in (rl28, gd28, ratio, vpp_res):
                continue

            # Lower is better.
            score = abs(ratio - 8.0) + (vpp_res / 0.01) + max(0.0, rl28 + 10.0) * 0.2 + abs(gd28) * 1e10
            results.append(
                {
                    "M_MAIN": mm,
                    "M_REP": mr,
                    "R_REP": rr,
                    "ratio": ratio,
                    "residual": vpp_res,
                    "rl28_db": rl28,
                    "gd28_s": gd28,
                    "score": score,
                }
            )

if not results:
    raise RuntimeError("No valid sweep points produced metrics.")

best = sorted(results, key=lambda x: x["score"])[0]

# Set best back into ADE.
ws["evalstring"](f'asiSetDesignVarVal(asiGetCurrentSession() "M_MAIN" "{best["M_MAIN"]}")')
ws["evalstring"](f'asiSetDesignVarVal(asiGetCurrentSession() "M_REP" "{best["M_REP"]}")')
ws["evalstring"](f'asiSetDesignVarVal(asiGetCurrentSession() "R_REP" "{best["R_REP"]}")')
try:
    ws["asiNetlist"](s)
except Exception:
    pass
ws["asiRunSimulation"](s)

# Sample S11 sweep for plotting.
freqs = np.logspace(math.log10(F_START_HZ), math.log10(F_STOP_HZ), N_PTS)
s11 = []
for f in freqs:
    z = cval(ws, f'value(v("/s11" ?result "sp") {f:.6e})')
    if z is None:
        z = complex(np.nan, np.nan)
    s11.append(z)

s11 = np.array(s11, dtype=np.complex128)
rl = 20 * np.log10(np.abs(s11))

# Return loss plot.
plt.figure(figsize=(7, 4.2))
plt.semilogx(freqs / 1e9, rl, lw=1.8)
plt.axvline(28.0, ls="--", lw=1)
plt.axhline(-10.0, ls=":", lw=1)
plt.xlabel("Frequency (GHz)")
plt.ylabel("Return Loss dB (S11)")
plt.title("Best Sweep Point Return Loss")
plt.grid(True, which="both", alpha=0.3)
plt.tight_layout()
plt.savefig(OUT_RL, dpi=170)
plt.close()

# Smith-like complex plane plot.
plt.figure(figsize=(5.2, 5.2))
th = np.linspace(0, 2 * np.pi, 500)
plt.plot(np.cos(th), np.sin(th), "k-", lw=0.8, alpha=0.6)
plt.plot(s11.real, s11.imag, lw=1.6)
plt.scatter([s11.real[np.nanargmin(np.abs(freqs - 28e9))]], [s11.imag[np.nanargmin(np.abs(freqs - 28e9))]], s=28)
plt.gca().set_aspect("equal", "box")
plt.xlim(-1.1, 1.1)
plt.ylim(-1.1, 1.1)
plt.xlabel("Re{S11}")
plt.ylabel("Im{S11}")
plt.title("Smith-like S11 Trajectory (Best Point)")
plt.grid(True, alpha=0.3)
plt.tight_layout()
plt.savefig(OUT_SMITH, dpi=170)
plt.close()

OUT_JSON.write_text(json.dumps({"best": best, "top10": sorted(results, key=lambda x: x["score"])[:10]}, indent=2), encoding="utf-8")
print("BEST", best)
print("WROTE", str(OUT_JSON), str(OUT_RL), str(OUT_SMITH))
