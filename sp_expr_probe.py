from skillbridge import Workspace

ws = Workspace.open(5055)
s = ws["asiGetCurrentSession"]()

try:
    ws["evalstring"](
        "asiChangeAnalysis(asiGetCurrentSession() ?name 'sp ?enable t)"
    )
except Exception:
    pass
ws["evalstring"]("asiGenerateNetlist(asiGetCurrentSession())")
try:
    ws["asiNetlist"](s)
except Exception:
    pass
ws["asiRunSimulation"](s)

exprs = [
    'outputs(?map nil ?result "sp")',
    'value(v("/s11" ?result "sp") 2.8e10)',
    'value(v("s11" ?result "sp") 2.8e10)',
    'db20(mag(value(v("/s11" ?result "sp") 2.8e10)))',
    'db20(mag(value(v("s11" ?result "sp") 2.8e10)))',
    'value(v("/OUT_PAD" ?result "sp") 2.8e10)',
    'value(v("/D_out" ?result "sp") 2.8e10)',
]

for e in exprs:
    try:
        print(e, "=>", ws["evalstring"](e))
    except Exception as ex:
        print(e, "=> ERR", ex)
