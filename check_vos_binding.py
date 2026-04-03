from __future__ import annotations

from skillbridge import Workspace

NODES = ["V23:p", "V20:p", "V2:p", "V3:p", "V4:p", "V5:p", "OUT_PAD", "OUT_REP", "Vin_ILEQ0", "Vrep_ILEQ0"]


def E(ws, expr):
    try:
        return ws["evalstring"](expr)
    except Exception:
        return None


def set_var(ws, n, v):
    E(ws, f'asiSetDesignVarVal(asiGetCurrentSession() "{n}" "{v}")')


def run_tran(ws, sess):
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

    set_var(ws, "tau", f"{0.0:.6e}")

    for mv in [-50, 0, 50]:
        set_var(ws, "V_os", f"{mv*1e-3:.6e}")
        run_tran(ws, sess)
        print(f"\n=== V_os={mv:+.1f} mV ===")
        for t in [0.05e-9, 0.2e-9, 0.5e-9]:
            vals = []
            for n in NODES:
                v = read(ws, n, t)
                if v is not None:
                    vals.append(f"{n}={v:+.5f}")
            print(f"t={t*1e9:.2f}ns: " + ", ".join(vals))


if __name__ == '__main__':
    main()
