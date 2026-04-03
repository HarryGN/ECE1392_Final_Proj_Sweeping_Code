from __future__ import annotations

from skillbridge import Workspace


def E(ws, expr):
    try:
        return ws["evalstring"](expr)
    except Exception:
        return None


def set_var(ws, name, val):
    E(ws, f'asiSetDesignVarVal(asiGetCurrentSession() "{name}" "{val}")')


def run_tran(ws, sess):
    E(ws, "asiChangeAnalysis(asiGetCurrentSession() ?name 'tran ?enable t)")
    E(ws, "asiGenerateNetlist(asiGetCurrentSession())")
    try:
        ws["asiNetlist"](sess)
    except Exception:
        pass
    ws["asiRunSimulation"](sess)


def read_v(ws, node, t):
    r = E(ws, f'value(v("{node}" ?result "tran") {t:.6e})')
    try:
        return float(str(r))
    except Exception:
        return None


def main():
    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()

    # Use a stable tau point found earlier
    set_var(ws, "tau", f"{10e-12:.6e}")

    # Sweep Vos at multiple evaluation times
    eval_times = [0.2e-9, 0.4e-9, 0.6e-9, 0.8e-9, 1.0e-9, 1.2e-9, 1.5e-9]
    vos_list = [-50e-3, -20e-3, 0.0, 20e-3, 50e-3]

    for t in eval_times:
        print(f"\n=== eval_time = {t*1e9:.2f} ns ===")
        for vos in vos_list:
            set_var(ws, "V_os", f"{vos:.6e}")
            run_tran(ws, sess)
            d = read_v(ws, "D_Out", t)
            b = read_v(ws, "DB_Out", t)
            if d is None or b is None:
                print(f"V_os={vos*1e3:+6.1f} mV -> FAIL")
            else:
                print(f"V_os={vos*1e3:+6.1f} mV -> D={d:+.6f}, DB={b:+.6f}, diff={d-b:+.6f}")


if __name__ == '__main__':
    main()
