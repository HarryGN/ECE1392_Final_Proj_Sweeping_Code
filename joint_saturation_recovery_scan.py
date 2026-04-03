from __future__ import annotations

import json
from itertools import product
from pathlib import Path

from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
OUT = ROOT / "joint_saturation_recovery_result.json"

AVDDL_VALUES = [0.40, 0.45, 0.50, 0.55, 0.60, 0.65, 0.70]
M_MAIN_BTM_VALUES = [24, 32, 48, 64, 80, 96, 112, 128]
CTRL_VALUES = [
    ("00", "0", "0"),
    ("01", "0", "0.8"),
    ("11", "0.8", "0.8"),
]


def safe_eval(ws, expr: str):
    try:
        return ws["evalstring"](expr)
    except Exception:
        return None


def set_var(ws, name: str, value):
    safe_eval(ws, f'asiSetDesignVarVal(asiGetCurrentSession() "{name}" "{value}")')


def run_once(ws, sess):
    safe_eval(ws, "asiGenerateNetlist(asiGetCurrentSession())")
    try:
        ws["asiNetlist"](sess)
    except Exception:
        pass
    ws["asiRunSimulation"](sess)


def get_region(ws, dev):
    v = safe_eval(ws, f'OP("{dev}" "region")')
    return None if v is None else str(v)


def score(reg_m4: str | None, reg_m9: str | None):
    # Lower is better; 0 means both saturation.
    if reg_m4 == "2" and reg_m9 == "2":
        return 0
    penalty = 0
    penalty += 0 if reg_m4 == "2" else 1
    penalty += 0 if reg_m9 == "2" else 1
    return penalty


def main():
    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()

    rows = []
    found = None

    for avddl, mmb, (ctrl_label, c0, c1) in product(AVDDL_VALUES, M_MAIN_BTM_VALUES, CTRL_VALUES):
        set_var(ws, "AVDDL", f"{avddl:.2f}")
        set_var(ws, "M_MAIN_BTM", str(mmb))
        set_var(ws, "ctrl0", c0)
        set_var(ws, "ctrl1", c1)

        run_once(ws, sess)

        reg_m4 = get_region(ws, "/M4")
        reg_m9 = get_region(ws, "/M9<0>")

        rec = {
            "AVDDL": f"{avddl:.2f}",
            "M_MAIN_BTM": mmb,
            "ctrl": ctrl_label,
            "ctrl0": c0,
            "ctrl1": c1,
            "M4_region": reg_m4,
            "M9_0_region": reg_m9,
            "both_sat": (reg_m4 == "2" and reg_m9 == "2"),
            "score": score(reg_m4, reg_m9),
        }
        rows.append(rec)

        if rec["both_sat"]:
            found = rec
            break

    best = sorted(rows, key=lambda r: (r["score"], abs(float(r["AVDDL"]) - 0.55), r["M_MAIN_BTM"]))[0] if rows else None

    # Set best found point back for convenience.
    if found is not None:
        set_var(ws, "AVDDL", found["AVDDL"])
        set_var(ws, "M_MAIN_BTM", str(found["M_MAIN_BTM"]))
        set_var(ws, "ctrl0", found["ctrl0"])
        set_var(ws, "ctrl1", found["ctrl1"])
    elif best is not None:
        set_var(ws, "AVDDL", best["AVDDL"])
        set_var(ws, "M_MAIN_BTM", str(best["M_MAIN_BTM"]))
        set_var(ws, "ctrl0", best["ctrl0"])
        set_var(ws, "ctrl1", best["ctrl1"])

    payload = {
        "search_space": {
            "AVDDL": AVDDL_VALUES,
            "M_MAIN_BTM": M_MAIN_BTM_VALUES,
            "ctrl": ["00", "01", "11"],
        },
        "num_evaluated": len(rows),
        "found_both_sat": found is not None,
        "saturated_point": found,
        "best_available": best,
        "top10": sorted(rows, key=lambda r: (r["score"], abs(float(r["AVDDL"]) - 0.55), r["M_MAIN_BTM"]))[:10],
    }

    OUT.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps(payload, indent=2))


if __name__ == "__main__":
    main()
