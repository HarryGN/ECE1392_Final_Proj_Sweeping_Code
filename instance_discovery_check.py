from __future__ import annotations

import json
from pathlib import Path

from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
OUT = ROOT / "instance_discovery_check_result.json"

DEVICE_HINTS = ["M4", "M11", "M9", "M16"]
NODE_HINTS = ["D_out", "DB_out", "d_out", "db_out"]


def safe_eval(ws, expr: str):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"__error__": str(ex), "__expr__": expr}


def to_jsonable(obj):
    if isinstance(obj, (str, int, float, bool)) or obj is None:
        return obj
    if isinstance(obj, dict):
        return {str(k): to_jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [to_jsonable(v) for v in obj]
    return str(obj)


def norm_list(v):
    if isinstance(v, list):
        return [str(x) for x in v]
    return []


def filter_tokens(items: list[str], hints: list[str]):
    out = []
    for item in items:
        low = item.lower()
        if any(h.lower() in low for h in hints):
            out.append(item)
    return sorted(set(out))


def main():
    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()

    # Force a short dummy transient so outputs/OP data can be inspected.
    try:
        ws["evalstring"]("asiChangeAnalysis(asiGetCurrentSession() ?name 'tran ?enable t ?stop \"1n\")")
    except Exception:
        pass

    ws["evalstring"]("asiGenerateNetlist(asiGetCurrentSession())")
    try:
        ws["asiNetlist"](sess)
    except Exception:
        pass
    ws["asiRunSimulation"](sess)

    query_map = {
        "results_default": 'results()',
        "results_map_nil": 'results(?map nil)',
        "outputs_tran": 'outputs(?map nil ?result "tran")',
        "outputs_sp": 'outputs(?map nil ?result "sp")',
        "outputs_dc": 'outputs(?map nil ?result "dc")',
        "outputs_dcOpInfo": 'outputs(?map nil ?result "dcOpInfo")',
        "outputs_oppoint": 'outputs(?map nil ?result "oppoint")',
        "outputs_ac": 'outputs(?map nil ?result "ac")',
        "outputs_instance": 'outputs(?map nil ?result "instance")',
        "outputs_subckts": 'outputs(?map nil ?result "subckts")',
        "outputs_primitives": 'outputs(?map nil ?result "primitives")',
        "select_results": 'selectResults()',
        "current_results": 'asiGetCurrentResults(asiGetCurrentSession())',
    }

    raw = {k: safe_eval(ws, expr) for k, expr in query_map.items()}

    flat_tokens = []
    for v in raw.values():
        if isinstance(v, list):
            flat_tokens.extend(str(x) for x in v)

    matched_devices = filter_tokens(flat_tokens, DEVICE_HINTS)
    matched_nodes = filter_tokens(flat_tokens, NODE_HINTS)

    # Try explicit hierarchical guesses for nodes.
    node_guess_exprs = []
    for prefix in ["", "/I0", "/I1", "/RX", "/DUT", "/TOP/I0", "/I0/RX"]:
        for node in ["D_out", "DB_out", "d_out", "db_out"]:
            path = f"{prefix}/{node}" if prefix else f"/{node}"
            node_guess_exprs.append((path, f'peak(value(v("{path}" ?result "tran") 1n))'))

    node_guess_results = {}
    for path, expr in node_guess_exprs:
        node_guess_results[path] = safe_eval(ws, expr)

    existing_node_paths = [p for p, v in node_guess_results.items() if (not isinstance(v, dict)) and (v is not None)]

    # Try explicit device OP reads on guessed hierarchical paths.
    dev_guess_paths = []
    for prefix in ["", "/I0", "/I1", "/RX", "/DUT", "/TOP/I0", "/I0/RX"]:
        for dev in ["M4", "M11", "M9<0>", "M9<1>", "M16<0>", "M16<1>"]:
            path = f"{prefix}/{dev}" if prefix else f"/{dev}"
            dev_guess_paths.append(path)

    dev_region_results = {}
    for path in dev_guess_paths:
        dev_region_results[path] = safe_eval(ws, f'OP("{path}" "region")')

    existing_dev_paths = [p for p, v in dev_region_results.items() if (not isinstance(v, dict)) and (v is not None)]

    payload = {
        "dummy_tran_stop": "1n",
        "query_results": to_jsonable(raw),
        "matched_device_tokens": matched_devices,
        "matched_node_tokens": matched_nodes,
        "node_guess_results": to_jsonable(node_guess_results),
        "existing_node_paths": existing_node_paths,
        "dev_region_results": to_jsonable(dev_region_results),
        "existing_device_paths": existing_dev_paths,
        "stop_condition": {
            "no_node_paths_found": len(existing_node_paths) == 0,
            "no_device_op_paths_found": len(existing_dev_paths) == 0,
        },
    }

    OUT.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps(payload, indent=2))


if __name__ == "__main__":
    main()
