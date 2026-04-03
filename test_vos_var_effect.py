from skillbridge import Workspace


def E(ws, expr):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"err": str(ex), "expr": expr}


def set_var(ws, n, v):
    return E(ws, f'asiSetDesignVarVal(asiGetCurrentSession() "{n}" "{v}")')


def run(ws, sess):
    E(ws, "asiChangeAnalysis(asiGetCurrentSession() ?name 'tran ?enable t)")
    E(ws, "asiGenerateNetlist(asiGetCurrentSession())")
    try:
        ws["asiNetlist"](sess)
    except Exception:
        pass
    ws["asiRunSimulation"](sess)


def val(ws, t):
    d = E(ws, f'value(v("D_Out" ?result "tran") {t:.6e})')
    b = E(ws, f'value(v("DB_Out" ?result "tran") {t:.6e})')
    return d, b


def main():
    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()

    set_var(ws, "tau", "0")

    for v in [0.8, 0.2, 0.0, -0.2, 0.05]:
        print(f"\n=== vos_var={v} ===")
        print("set", set_var(ws, "vos_var", f"{v}"))
        run(ws, sess)
        for t in [130e-12, 1e-9]:
            d,b = val(ws,t)
            print(f"t={t*1e12:.0f}ps D={d} DB={b}")


if __name__ == '__main__':
    main()
