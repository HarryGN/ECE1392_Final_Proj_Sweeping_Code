from skillbridge import Workspace
ws = Workspace.open(5055)

HOME = "/nfs/ug/homes-0/g/guanhao7"

# Check the tb_SBD_top simulation directory which has previously been run
for path in [
    f"{HOME}/simulation/harry_guan_ece1392_2026/tb_SBD_top",
    f"{HOME}/simulation/harry_guan_ece1392_2026/tb_SBD_top/spectre",
    f"{HOME}/simulation/harry_guan_ece1392_2026/tb_SBD_top/spectre/schematic",
    f"{HOME}/simulation/harry_guan_ece1392_2026/tb_SBD_top/spectre/schematic/psf",
]:
    try:
        r = ws['evalstring'](f'getDirFiles("{path}")')
        print(f".../{'/'.join(path.split('/')[-3:])}: {r}")
    except Exception as e:
        print(f".../{path.split('/')[-1]}: NO ({str(e)[30:80]})")
