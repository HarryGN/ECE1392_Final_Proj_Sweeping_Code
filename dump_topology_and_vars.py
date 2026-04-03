from __future__ import annotations

import json
from pathlib import Path
from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
OUT_JSON = ROOT / "rx_topology_dump.json"

TARGET_NETS = ["Vb", "Vd", "D_Out", "DB_Out"]


def stringify(value):
    if value is None:
        return None
    try:
        return str(value)
    except Exception:
        return repr(value)


def get_design_vars(ws):
    raw = ws["evalstring"]("asiGetDesignVarList(asiGetCurrentSession())")
    out = {}
    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, (list, tuple)) and len(item) >= 2:
                out[str(item[0])] = str(item[1])
    return out


def get_inst_pin_map(inst):
    pins = []
    try:
        for term in inst.inst_terms:
            term_name = getattr(term, "name", None)
            net = getattr(term, "net", None)
            net_name = getattr(net, "name", None) if net is not None else None
            pins.append({
                "pin": stringify(term_name),
                "net": stringify(net_name),
            })
    except Exception as exc:
        pins.append({"pin": "<ERROR>", "net": stringify(exc)})
    return pins


def get_net_connectivity(cv, target_net):
    result = {
        "net": target_net,
        "connections": [],
    }
    for inst in cv.instances:
        try:
            hits = []
            for term in inst.inst_terms:
                net = getattr(term, "net", None)
                net_name = getattr(net, "name", None) if net is not None else None
                if net_name == target_net:
                    hits.append(stringify(getattr(term, "name", None)))
            if hits:
                master = inst.master
                result["connections"].append({
                    "instance": stringify(inst.name),
                    "lib": stringify(getattr(getattr(master, "lib", None), "name", None)),
                    "cell": stringify(getattr(master, "cell_name", None)),
                    "pins_on_target_net": hits,
                    "all_pins": get_inst_pin_map(inst),
                })
        except Exception as exc:
            result["connections"].append({
                "instance": stringify(getattr(inst, "name", None)),
                "error": stringify(exc),
            })
    return result


def get_instances_summary(cv):
    rows = []
    for inst in cv.instances:
        try:
            master = inst.master
            rows.append({
                "instance": stringify(inst.name),
                "lib": stringify(getattr(getattr(master, "lib", None), "name", None)),
                "cell": stringify(getattr(master, "cell_name", None)),
                "pins": get_inst_pin_map(inst),
            })
        except Exception as exc:
            rows.append({"instance": stringify(getattr(inst, "name", None)), "error": stringify(exc)})
    return rows


def main():
    ws = Workspace.open(5055)
    cv = ws.db.open_cell_view_by_type(
        "harry_guan_ece1392_2026", "tb_SBD_top", "schematic", "schematic", "r"
    )

    design_vars = get_design_vars(ws)
    net_info = {net: get_net_connectivity(cv, net) for net in TARGET_NETS}
    all_instances = get_instances_summary(cv)

    payload = {
        "design_variables": design_vars,
        "target_nets": net_info,
        "all_instances": all_instances,
    }

    OUT_JSON.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    print("Design variables:")
    for key in sorted(design_vars):
        print(f"  {key} = {design_vars[key]}")

    print("\nTarget net connectivity:")
    for net in TARGET_NETS:
        print(f"\n[{net}]")
        for row in net_info[net]["connections"]:
            if "error" in row:
                print(f"  {row['instance']}: ERROR {row['error']}")
                continue
            print(f"  {row['instance']} ({row['lib']}/{row['cell']}) pins={row['pins_on_target_net']}")
            for pin in row["all_pins"]:
                print(f"    {pin['pin']} -> {pin['net']}")

    print(f"\nJSON -> {OUT_JSON}")


if __name__ == "__main__":
    main()
