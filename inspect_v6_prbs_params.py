from skillbridge import Workspace

ws = Workspace.open(5055)
cv = ws.db.open_cell_view_by_type(
    "harry_guan_ece1392_2026", "tb_SBD_top", "schematic", "schematic", "r"
)

for inst in cv.instances:
    if inst.name != "V6":
        continue
    cdf = ws.cdf.get_inst_c_d_f(inst)
    print("V6 CDF params:")
    for p in cdf.parameters:
        try:
            print(f"{p.name} = {p.value!r}")
        except Exception as exc:
            print(f"{p.name} = <ERR {exc}>")
    break
