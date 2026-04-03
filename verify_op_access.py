from __future__ import annotations

import json
from pathlib import Path

from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
OUT = ROOT / "verify_op_access_result.json"

PREFIXES = ["/I0", "/I1", "/RX", "/DUT", "/TOP/I0", "/I0/RX", ""]
DEVICES = ["M4", "M11", "M9", "M16", "M9<0>", "M9<1>", "M16<0>", "M16<1>"]


def safe_eval(ws, expr: str):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"__error__": str(ex), "__expr__": expr}


def jsonable(obj):
    if isinstance(obj, (str, int, float, bool)) or obj is None:
        return obj
    if isinstance(obj, dict):
        return {str(k): jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [jsonable(v) for v in obj]
    return str(obj)


def main():
    ws = Workspace.open(5055)

    dcop_outputs = safe_eval(ws, 'outputs(?result "dcOpInfo")')
    dcop_list = [str(x) for x in dcop_outputs] if isinstance(dcop_outputs, list) else []

    contains_targets = {
        name: any(name.lower() in item.lower() for item in dcop_list)
        for name in ["M4", "M11", "M9", "M16"]
    }

    direct_expr = 'OP("/I0/M4" "region")'
    direct_value = safe_eval(ws, direct_expr)

    prefix_trials = {}
    found_paths = {}
    for prefix in PREFIXES:
        for dev in DEVICES:
            path = f"{prefix}/{dev}" if prefix else f"/{dev}"
            expr = f'OP("{path}" "region")'
            val = safe_eval(ws, expr)
            prefix_trials[path] = jsonable(val)
            if not isinstance(val, dict) and val is not None:
                found_paths[path] = jsonable(val)

    payload = {
        "dcOpInfo_outputs": dcop_list,
        "contains_targets": contains_targets,
        "direct_check": {
            "expr": direct_expr,
            "value": jsonable(direct_value),
            "visible": (not isinstance(direct_value, dict) and direct_value is not None),
        },
        "found_paths": found_paths,
        "prefix_trials": prefix_trials,
    }

    OUT.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps(payload, indent=2))


if __name__ == "__main__":
    main()
