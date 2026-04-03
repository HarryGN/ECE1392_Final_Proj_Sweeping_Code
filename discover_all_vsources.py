from __future__ import annotations

import json
from pathlib import Path
from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
OUT = ROOT / "discover_all_vsources.json"


def safe_eval(ws, expr: str):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"__error__": str(ex)}


def is_ok(v):
    return not isinstance(v, dict)


def main():
    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()

    print("\n" + "="*70)
    print("Discovering All Voltage Sources in Design")
    print("="*70)

    # Get all design instances
    instances_raw = safe_eval(ws, "asiGetInstances(asiGetCurrentSession())")

    result = {
        "vsources": [],
        "note": "Looking for AC-driven sources"
    }

    if isinstance(instances_raw, list):
        for inst in instances_raw:
            if isinstance(inst, (list, tuple)) and len(inst) > 0:
                inst_name = str(inst[0])
                
                # Try to get parameters
                params_raw = safe_eval(
                    ws, f'asiGetInstAttr(asiGetCurrentSession() "{inst_name}" ?name "instanceParameters")'
                )
                
                result["vsources"].append({
                    "name": inst_name,
                    "parameters_raw": str(params_raw)[:200] if params_raw else None,
                })
                
                print(f"\n[{inst_name}]")
                print(f"  Raw params: {str(params_raw)[:150]}")

    OUT.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"\n\n>>> Full results → {OUT}")
    print("="*70)
    print("\n⚠ NEXT STEP:")
    print("  Harry, 请告诉我:")
    print("  1. 哪个 Vsource 驱动 OUT_PAD？")
    print("  2. 哪个 Vsource 驱动 OUT_REP？")
    print("  3. 这些源的具体名字是什么？(e.g., V1, Vin, PORT0, etc.)")
    print("  4. 它们当前的 AC MAGNITUDE 和 PHASE 参数是什么？")
    print("="*70)


if __name__ == "__main__":
    main()
