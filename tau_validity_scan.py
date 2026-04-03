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


def val(ws, node, t):
    r = E(ws, f'value(v("{node}" ?result "tran") {t:.6e})')
    try:
        return float(str(r))
    except Exception:
        return None


def main():
    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()

    for ps in range(-40, 41, 5):
        set_var(ws, "tau", f"{ps*1e-12:.6e}")
        set_var(ws, "V_os", "0")
        run(ws, sess)
        d = val(ws, "D_Out", 1e-9)
        b = val(ws, "DB_Out", 1e-9)
        if d is None or b is None:
            print(f"tau={ps:+4d} ps -> FAIL")
        else:
            print(f"tau={ps:+4d} ps -> OK  D={d:+.4e}  DB={b:+.4e}  diff={d-b:+.4e}")


if __name__ == '__main__':
    main()
