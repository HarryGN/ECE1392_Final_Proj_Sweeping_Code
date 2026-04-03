from skillbridge import Workspace


def E(ws, expr):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"err": str(ex), "expr": expr}


def main():
    ws = Workspace.open(5055)
    exprs = [
        'value(v("D_Out" ?result "tran") 0)',
        'value(v("D_Out" ?result "tran") 1e-12)',
        'value(v("D_Out" ?result "tran") 1p)',
        'value(v("D_Out" ?result "tran") 1e-10)',
        'value(v("D_Out" ?result "tran") 100p)',
        'value(v("D_Out" ?result "tran") 1e-9)',
        'value(v("D_Out" ?result "tran") 1n)',
        'drGetWaveformYVec(v("D_Out" ?result "tran"))',
        'drVectorLength(drGetWaveformYVec(v("D_Out" ?result "tran")))',
        'drGetElem(drGetWaveformYVec(v("D_Out" ?result "tran")) 0)',
    ]
    for e in exprs:
        print("EXPR:", e)
        print(E(ws, e))


if __name__ == '__main__':
    main()
