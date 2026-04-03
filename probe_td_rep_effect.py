from skillbridge import Workspace
import time

ws = Workspace.open(5055)
sess = ws["asiGetCurrentSession"]()

def E(expr):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"__error__": str(ex)}

def set_var(name, value):
    E(f'asiSetDesignVarVal(asiGetCurrentSession() "{name}" "{value}")')

def run_tran():
    E("asiGenerateNetlist(asiGetCurrentSession())")
    ws["asiRunSimulation"](sess)
    for _ in range(40):
        p = E('value(v("PRBS_REP" ?result "tran") 2.5n)')
        if p not in (None, "nil") and not isinstance(p, dict):
            return True
        time.sleep(0.25)
    return False

def probe(node, t):
    v = E(f'value(v("{node}" ?result "tran") {t:.6e})')
    try:
        return float(str(v))
    except Exception:
        return None

for td in (-10e-12, 0.0, 10e-12):
    set_var("td_rep", f"{td:.6e}")
    ok = run_tran()
    print(f"\ntd_rep={td*1e12:+.1f} ps  run_ok={ok}")
    for node in ["PRBS_REP", "Vb", "Vd"]:
        vals = []
        for t in [2.00e-9, 2.01e-9, 2.02e-9, 2.03e-9, 2.04e-9, 2.05e-9]:
            vals.append(probe(node, t))
        print(node, vals)
