from __future__ import annotations

import json
from pathlib import Path

from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
OUT = ROOT / "final_dc_check_autotune_result.json"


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


def read_regions(ws):
    m4 = safe_eval(ws, 'OP("/M4" "region")')
    m9 = safe_eval(ws, 'OP("/M9<0>" "region")')
    return m4, m9


def is_sat(v):
    return str(v) == "2"


def main():
    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()

    # Final DC check at current point.
    run_once(ws, sess)
    m4_0, m9_0 = read_regions(ws)

    rows = []
    rows.append({"AVDDL": safe_eval(ws, 'asiGetDesignVarVal(asiGetCurrentSession() "AVDDL")'), "M4": None if m4_0 is None else str(m4_0), "M9_0": None if m9_0 is None else str(m9_0), "pass": is_sat(m4_0) and is_sat(m9_0), "initial": True})

    found = is_sat(m4_0) and is_sat(m9_0)
    best = rows[-1]

    # Auto-tune AVDDL if not both saturated.
    if not found:
        for avddl in [0.30, 0.35, 0.40, 0.45, 0.50, 0.55, 0.60, 0.65, 0.70, 0.75, 0.80]:
            set_var(ws, "AVDDL", f"{avddl:.2f}")
            run_once(ws, sess)
            m4, m9 = read_regions(ws)
            rec = {
                "AVDDL": f"{avddl:.2f}",
                "M4": None if m4 is None else str(m4),
                "M9_0": None if m9 is None else str(m9),
                "pass": is_sat(m4) and is_sat(m9),
                "initial": False,
            }
            rows.append(rec)
            if rec["pass"]:
                found = True
                best = rec
                break
            best = rec

    payload = {
        "task": "Final DC Check with AVDDL auto-tune",
        "required": "OP('/M4' 'region') == 2 and OP('/M9<0>' 'region') == 2",
        "initial": rows[0],
        "autotune_rows": rows,
        "success": found,
        "final": best,
        "message": "Saturated point found" if found else "No saturated point found in AVDDL sweep",
    }

    OUT.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps(payload, indent=2))


if __name__ == "__main__":
    main()
