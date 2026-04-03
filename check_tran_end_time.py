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

    tests = [
        'xvalues(v("D_Out" ?result "tran"))',
        'drGetWaveformXVec(v("D_Out" ?result "tran"))',
        'drVectorLength(drGetWaveformXVec(v("D_Out" ?result "tran")))',
        'value(v("D_Out" ?result "tran") 1p)',
        'value(v("D_Out" ?result "tran") 10p)',
        'value(v("D_Out" ?result "tran") 50p)',
        'value(v("D_Out" ?result "tran") 100p)',
        'value(v("D_Out" ?result "tran") 130p)',
        'value(v("D_Out" ?result "tran") 200p)',
        'value(v("D_Out" ?result "tran") 500p)',
        'value(v("D_Out" ?result "tran") 1n)',
    ]
    for t in tests:
        print("EXPR:", t)
        print(E(ws, t))


if __name__ == '__main__':
    main()
