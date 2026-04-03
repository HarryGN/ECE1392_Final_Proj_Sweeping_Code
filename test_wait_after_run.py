import time
from skillbridge import Workspace


def E(ws, expr):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"err": str(ex), "expr": expr}


def main():
    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()

    E(ws, 'asiSetDesignVarVal(asiGetCurrentSession() "tau" "0")')
    E(ws, 'asiSetDesignVarVal(asiGetCurrentSession() "vos_var" "0.8")')

    E(ws, "asiGenerateNetlist(asiGetCurrentSession())")
    try:
        ws["asiNetlist"](sess)
    except Exception:
        pass
    ws["asiRunSimulation"](sess)

    for i in range(10):
        time.sleep(1)
        d = E(ws, 'value(v("D_Out" ?result "tran") 1n)')
        print(i+1, d)


if __name__ == '__main__':
    main()
