from skillbridge import Workspace


def E(ws, expr):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"err": str(ex), "expr": expr}


def set_var(ws, n, v):
    return E(ws, f'asiSetDesignVarVal(asiGetCurrentSession() "{n}" "{v}")')


def main():
    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()

    set_var(ws, "tau", "0")
    set_var(ws, "vos_var", "0.8")

    print("before results", E(ws, "results()"))
    print("before D@1n", E(ws, 'value(v("D_Out" ?result "tran") 1n)'))

    # no asiChangeAnalysis
    E(ws, "asiGenerateNetlist(asiGetCurrentSession())")
    try:
        ws["asiNetlist"](sess)
    except Exception:
        pass
    ws["asiRunSimulation"](sess)

    print("after results", E(ws, "results()"))
    print("after D@130p", E(ws, 'value(v("D_Out" ?result "tran") 130p)'))
    print("after D@1n", E(ws, 'value(v("D_Out" ?result "tran") 1n)'))
    print("after DB@130p", E(ws, 'value(v("DB_Out" ?result "tran") 130p)'))
    print("after DB@1n", E(ws, 'value(v("DB_Out" ?result "tran") 1n)'))


if __name__ == '__main__':
    main()
