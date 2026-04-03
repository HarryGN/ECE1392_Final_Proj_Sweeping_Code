from skillbridge import Workspace

ws = Workspace.open(5055)
cv = ws.db.open_cell_view_by_type(
    "harry_guan_ece1392_2026", "tb_SBD_top", "schematic", "schematic", "r"
)

print("PRBS source connectivity:")
for inst in cv.instances:
    name = inst.name
    master = inst.master
    if master is None or master.cell_name != "vsource":
        continue
    cdf = ws.cdf.get_inst_c_d_f(inst)
    src_type = None
    td = None
    try:
        src_type = cdf.src_type.value
    except Exception:
        pass
    try:
        td = cdf.td.value
    except Exception:
        pass
    if src_type != "prbs":
        continue

    print(f"\n{name}: td={td!r}")
    try:
        for term in inst.inst_terms:
            term_name = getattr(term, 'name', None)
            net = getattr(term, 'net', None)
            net_name = getattr(net, 'name', None) if net is not None else None
            print(f"  term={term_name!r} net={net_name!r}")
    except Exception as exc:
        print(f"  ERROR reading terms: {exc}")
