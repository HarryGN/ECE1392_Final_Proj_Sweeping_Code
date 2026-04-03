from skillbridge import Workspace


def E(ws, expr):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"err": str(ex), "expr": expr}


def main():
    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()
    E(ws, "asiChangeAnalysis(asiGetCurrentSession() ?name 'tran ?enable t)")
    E(ws, "asiGenerateNetlist(asiGetCurrentSession())")
    try:
        ws["asiNetlist"](sess)
    except Exception:
        pass
    ws["asiRunSimulation"](sess)

    for t in [130e-12, 1e-9]:
        print("t=", t)
        for n in ["D_Out", "/D_Out", "DB_Out", "/DB_Out", "OUT_PAD", "/OUT_PAD", "OUT_REP", "/OUT_REP"]:
            print(n, E(ws, f'value(v("{n}" ?result "tran") {t:.6e})'))


if __name__ == '__main__':
    main()
