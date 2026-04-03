from skillbridge import Workspace

ws = Workspace.open(5055)
cv = ws.db.open_cell_view_by_type(
    "harry_guan_ece1392_2026", "tb_SBD_top", "schematic", "schematic", "a"
)

patched = []
for inst in cv.instances:
    name = inst.name
    master = inst.master
    if master is None or master.cell_name != "vsource":
        continue
    cdf = ws.cdf.get_inst_c_d_f(inst)
    try:
        src_type = cdf.src_type.value
    except Exception:
        src_type = None
    if src_type != "prbs":
        continue

    plus_net = None
    for term in inst.inst_terms:
        if getattr(term, 'name', None) == 'PLUS':
            net = getattr(term, 'net', None)
            plus_net = getattr(net, 'name', None) if net is not None else None
            break

    try:
        old_td = cdf.td.value
    except Exception:
        old_td = None

    if name == "V6" or plus_net == "PRBS_REP":
        cdf.td.value = "td_rep"
        patched.append((name, plus_net, old_td, "td_rep"))
    elif name == "V8":
        cdf.td.value = ""
        patched.append((name, plus_net, old_td, ""))

ws.db.save(cv)
ws.db.close(cv)

print("Patched sources:")
for row in patched:
    print(row)
