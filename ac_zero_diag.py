from skillbridge import Workspace

ws = Workspace.open(5055)
s = ws["asiGetCurrentSession"]()

# Keep AC enabled.
try:
    ws["evalstring"]("asiChangeAnalysis(asiGetCurrentSession() ?name 'ac ?enable t)")
except Exception:
    pass

ws["evalstring"]("asiGenerateNetlist(asiGetCurrentSession())")
try:
    ws["asiNetlist"](s)
except Exception:
    pass
ws["asiRunSimulation"](s)

exprs = [
    'value(v("D_Out" ?result "ac") 2.8e10)',
    'value(v("DB_Out" ?result "ac") 2.8e10)',
    'value(v("OUT_PAD" ?result "ac") 2.8e10)',
    'value(v("OUT_REP" ?result "ac") 2.8e10)',
    'value(v("PORT0:p" ?result "ac") 2.8e10)',
    'value(v("V0:p" ?result "ac") 2.8e10)',
    'value(v("VDC" ?result "ac") 2.8e10)',
]

for e in exprs:
    try:
        print(e, "=>", ws["evalstring"](e))
    except Exception as ex:
        print(e, "=> ERR", ex)
