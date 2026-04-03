from __future__ import annotations

from skillbridge import Workspace


def E(ws, expr):
    try:
        return ws["evalstring"](expr)
    except Exception:
        return None


def set_var(ws, n, v):
    E(ws, f'asiSetDesignVarVal(asiGetCurrentSession() "{n}" "{v}")')


def run(ws, sess):
    E(ws, "asiChangeAnalysis(asiGetCurrentSession() ?name 'tran ?enable t)")
    E(ws, "asiGenerateNetlist(asiGetCurrentSession())")
    try:
        ws["asiNetlist"](sess)
    except Exception:
        pass
    ws["asiRunSimulation"](sess)


def read(ws, node, t):
    r = E(ws, f'value(v("{node}" ?result "tran") {t:.6e})')
    try:
        return float(str(r))
    except Exception:
        return None


def main():
    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()

    set_var(ws, "tau", f"{10e-12:.6e}")

    for mv in [-50, -20, -10, -5, 0, 5, 10, 20, 50]:
        set_var(ws, "V_os", f"{mv*1e-3:.6e}")
        run(ws, sess)
        d = read(ws, "D_Out", 1e-9)
        b = read(ws, "DB_Out", 1e-9)
        if d is None or b is None:
            print(f"V_os={mv:+6.1f} mV -> FAIL")
        else:
            print(f"V_os={mv:+6.1f} mV -> D={d:+.5f}  DB={b:+.5f}  diff={d-b:+.5f}")


if __name__ == '__main__':
    main()
