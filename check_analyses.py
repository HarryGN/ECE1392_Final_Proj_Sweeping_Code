from skillbridge import Workspace


def E(ws, expr):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"err": str(ex), "expr": expr}


def main():
    ws = Workspace.open(5055)
    exprs = [
        "results()",
        "outputs(?map nil ?result \"tran\")",
        "outputs(?map nil ?result \"ac\")",
        "asiGetAnalysisNameList(asiGetCurrentSession())",
        "asiGetAnalysis(asiGetCurrentSession() 'tran)",
        "asiGetAnalysis(asiGetCurrentSession() 'ac)",
        "asiGetDesignVarList(asiGetCurrentSession())",
        "v(\"D_Out\" ?result \"tran\")",
        "v(\"D_Out\" ?result \"ac\")",
    ]
    for ex in exprs:
        print("\nEXPR:", ex)
        print(E(ws, ex))


if __name__ == '__main__':
    main()
