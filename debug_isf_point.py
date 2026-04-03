from __future__ import annotations

from skillbridge import Workspace


def E(ws, expr):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"err": str(ex), "expr": expr}


def show(label, val):
    print(f"{label}: {val}")


def main():
    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()

    show("results_before", E(ws, "results()"))

    E(ws, 'asiSetDesignVarVal(asiGetCurrentSession() "tau" "0")')
    E(ws, 'asiSetDesignVarVal(asiGetCurrentSession() "V_os" "0")')

    r = E(ws, 'asiChangeAnalysis(asiGetCurrentSession() ?name \'tran ?enable t ?stop "2n")')
    show("changeAnalysis", r)
    show("genNet", E(ws, "asiGenerateNetlist(asiGetCurrentSession())"))
    try:
        show("netlist", ws["asiNetlist"](sess))
    except Exception as ex:
        show("netlist_err", str(ex))

    try:
        show("run", ws["asiRunSimulation"](sess))
    except Exception as ex:
        show("run_err", str(ex))

    show("results_after", E(ws, "results()"))
    show("outputs_tran", E(ws, 'outputs(?map nil ?result "tran")'))

    for t in [0.5e-9, 1e-9, 1.5e-9, 2e-9]:
        d = E(ws, f'value(v("D_Out" ?result "tran") {t:.6e})')
        b = E(ws, f'value(v("DB_Out" ?result "tran") {t:.6e})')
        show(f"D_Out@{t}", d)
        show(f"DB_Out@{t}", b)


if __name__ == "__main__":
    main()
