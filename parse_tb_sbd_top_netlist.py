from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(r"d:/ECE1392/Final_Proj")
SRC = ROOT / "tb_SBD_top_remote_netlist.scs"
OUT_JSON = ROOT / "tb_SBD_top_connectivity.json"
OUT_TXT = ROOT / "tb_SBD_top_connectivity.txt"


def join_continuations(text: str) -> list[str]:
    lines = text.splitlines()
    statements = []
    current = ""
    for raw in lines:
        line = raw.rstrip()
        if not line:
            if current:
                statements.append(current.strip())
                current = ""
            continue
        if line.lstrip().startswith("//"):
            if current:
                statements.append(current.strip())
                current = ""
            statements.append(line.strip())
            continue
        if line.endswith("\\"):
            current += line[:-1] + " "
        else:
            current += line
            statements.append(current.strip())
            current = ""
    if current:
        statements.append(current.strip())
    return statements


def parse_statement(stmt: str):
    if not stmt or stmt.startswith("//"):
        return None
    match = re.match(r"^(\S+)\s*\((.*?)\)\s*(\S+)\s*(.*)$", stmt)
    if not match:
        return None
    name, nodes_str, cell, params = match.groups()
    nodes = [n for n in nodes_str.split() if n]
    return {
        "instance": name,
        "nodes": nodes,
        "cell": cell,
        "params": params.strip(),
        "raw": stmt,
    }


def build_net_to_instances(instances):
    net_map = {}
    for inst in instances:
        for idx, net in enumerate(inst["nodes"]):
            net_map.setdefault(net, []).append({
                "instance": inst["instance"],
                "pin_index": idx,
                "cell": inst["cell"],
            })
    return net_map


def main():
    text = SRC.read_text(encoding="utf-16", errors="ignore")
    statements = join_continuations(text)
    instances = [p for p in (parse_statement(stmt) for stmt in statements) if p]
    net_map = build_net_to_instances(instances)

    payload = {
        "source": str(SRC),
        "instance_count": len(instances),
        "instances": instances,
        "nets": net_map,
    }
    OUT_JSON.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    with OUT_TXT.open("w", encoding="utf-8") as f:
        f.write("tb_SBD_top full connectivity\n")
        f.write("=" * 80 + "\n\n")
        f.write(f"Source: {SRC}\n")
        f.write(f"Instances: {len(instances)}\n\n")
        f.write("Instances\n")
        f.write("-" * 80 + "\n")
        for inst in instances:
            f.write(f"{inst['instance']}: {inst['cell']}\n")
            f.write(f"  nodes : {' '.join(inst['nodes'])}\n")
            f.write(f"  params: {inst['params']}\n\n")
        f.write("\nNets\n")
        f.write("-" * 80 + "\n")
        for net in sorted(net_map):
            f.write(f"{net}\n")
            for ref in net_map[net]:
                f.write(f"  - {ref['instance']} ({ref['cell']}) pin[{ref['pin_index']}]\n")
            f.write("\n")

    print(f"Parsed instances: {len(instances)}")
    print(f"JSON -> {OUT_JSON}")
    print(f"TXT  -> {OUT_TXT}")


if __name__ == "__main__":
    main()
