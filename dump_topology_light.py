from __future__ import annotations

import json
from pathlib import Path
from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
OUT_JSON = ROOT / "rx_topology_light.json"
TARGET_NETS = ["Vb", "Vd", "D_Out", "DB_Out"]
RX_VAR_HINTS = [
    "R_dummy", "c_comp", "td_rep", "nfin_REP", "nfin_REP_BTM",
    "nfin_ileq", "VBXTEQ_1", "VXTEQ_2", "V_CTRL0", "V_CTRL1",
    "CKB", "td_clk", "Vin_res", "Vrep_res", "Vin_cap", "Vrep_cap",
    "nfin_cross", "nfin_main", "nfin_latch_n", "nfin_latch_p"
]


def s(v):
    return None if v is None else str(v)


def get_design_vars(ws):
    raw = ws["evalstring"]("asiGetDesignVarList(asiGetCurrentSession())")
    out = {}
    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, (list, tuple)) and len(item) >= 2:
                out[str(item[0])] = str(item[1])
    return out


def get_inst_pins(inst):
    pins = []
    for term in inst.inst_terms:
        net = getattr(term, "net", None)
        pins.append({
            "pin": s(getattr(term, "name", None)),
            "net": s(getattr(net, "name", None) if net is not None else None),
        })
    return pins


def net_connections(cv, net_name):
    rows = []
    for inst in cv.instances:
        hits = []
        for term in inst.inst_terms:
            net = getattr(term, "net", None)
            if getattr(net, "name", None) == net_name:
                hits.append(s(getattr(term, "name", None)))
        if hits:
            master = inst.master
            rows.append({
                "instance": s(inst.name),
                "lib": s(getattr(getattr(master, "lib", None), "name", None)),
                "cell": s(getattr(master, "cell_name", None)),
                "pins_on_target_net": hits,
                "all_pins": get_inst_pins(inst),
            })
    return rows


def main():
    ws = Workspace.open(5055)
    cv = ws.db.open_cell_view_by_type(
        "harry_guan_ece1392_2026", "tb_SBD_top", "schematic", "schematic", "r"
    )
    design_vars = get_design_vars(ws)
    filtered_vars = {k: design_vars[k] for k in sorted(design_vars) if k in RX_VAR_HINTS or "REP" in k or "ILEQ" in k or "CK" in k}
    payload = {
        "design_variables_filtered": filtered_vars,
        "design_variables_all": design_vars,
        "nets": {net: net_connections(cv, net) for net in TARGET_NETS},
    }
    OUT_JSON.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps(payload, indent=2))
    print(f"JSON -> {OUT_JSON}")


if __name__ == "__main__":
    main()
