from skillbridge import Workspace
import time


def E(ws, expr):
    try:
        return ws["evalstring"](expr)
    except Exception:
        return None


def set_var(ws, name, val):
    E(ws, f'asiSetDesignVarVal(asiGetCurrentSession() "{name}" "{val}")')


def run(ws, sess):
    E(ws, "asiChangeAnalysis(asiGetCurrentSession() ?name 'tran ?enable t)")
    E(ws, "asiGenerateNetlist(asiGetCurrentSession())")
    try:
        ws["asiNetlist"](sess)
    except Exception:
        pass
    ws["asiRunSimulation"](sess)
    for _ in range(20):
        p = E(ws, 'value(v("D_Out" ?result "tran") 1n)')
        if p is not None and p != "nil":
            break
        time.sleep(0.2)


def read(ws, node, t):
    r = E(ws, f'value(v("{node}" ?result "tran") {t:.6e})')
    try:
        return float(str(r))
    except Exception:
        return None


def main():
    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()

    taus_ps = [-20, 0, 20]
    vos_vals = [-0.2, 0.0, 0.2]

    for tau_ps in taus_ps:
        set_var(ws, "tau", f"{tau_ps*1e-12:.6e}")
        print(f"\n=== tau={tau_ps:+} ps ===")
        for vos in vos_vals:
            set_var(ws, "vos_var", f"{vos:.6e}")
            run(ws, sess)
            out_pad = read(ws, "OUT_PAD", 130e-12)
            vin0 = read(ws, "Vin_ILEQ0", 130e-12)
            m8g = read(ws, "M8:g", 130e-12)
            dout = read(ws, "D_Out", 1e-9)
            db = read(ws, "DB_Out", 1e-9)
            print(f"vos_var={vos:+.3f} -> OUT_PAD@130p={out_pad}, Vin_ILEQ0@130p={vin0}, M8:g@130p={m8g}, D_Out@1n={dout}, DB_Out@1n={db}")


if __name__ == '__main__':
    main()
