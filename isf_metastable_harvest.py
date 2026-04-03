from __future__ import annotations

import argparse
import json
from pathlib import Path
import time

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")


def safe_eval(ws, expr: str):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"__error__": str(ex), "__expr__": expr}


def is_ok(v) -> bool:
    return v is not None and not isinstance(v, dict) and v != "nil"


def parse_si_time(s: str) -> float:
    s = s.strip().lower()
    scale = {
        "f": 1e-15,
        "p": 1e-12,
        "n": 1e-9,
        "u": 1e-6,
        "m": 1e-3,
        "": 1.0,
    }
    if s[-1].isalpha():
        return float(s[:-1]) * scale[s[-1]]
    return float(s)


def set_var(ws, name: str, value: str):
    safe_eval(ws, f'asiSetDesignVarVal(asiGetCurrentSession() "{name}" "{value}")')


def run_tran(ws, sess, stop_time: str = "2n"):
    # NOTE: asiChangeAnalysis is intentionally OMITTED — calling it mid-session
    # corrupts the waveform DB so subsequent value() calls return None.
    # The tran analysis stop time must be pre-configured in ADE (default 2ns).
    safe_eval(ws, "asiGenerateNetlist(asiGetCurrentSession())")
    ws["asiRunSimulation"](sess)

    # Skillbridge run call can return before waveform DB is query-ready.
    # Poll a known transient node to avoid reading None immediately.
    for _ in range(30):
        probe = safe_eval(ws, 'value(v("D_Out" ?result "tran") 1n)')
        if is_ok(probe):
            break
        time.sleep(0.25)


def read_v_tran(ws, node: str, t_sec: float):
    v = safe_eval(ws, f'value(v("{node}" ?result "tran") {t_sec:.6e})')
    if is_ok(v):
        try:
            return float(str(v))
        except Exception:
            return None
    return None


def vos_binding_precheck(ws, sess, tau_var: str, vos_var: str, t_meas_s: float) -> dict:
    """Verify V_os is actually coupled to the bench by checking node changes across V_os sweep.

    Supports both the legacy series-injection topology and the new asymmetric-bias topology
    (where vos_var appears as (Vrep_ILEQ - Vin_ILEQ) differential rather than in the step source).
    Uses a wider sweep (-0.2V..+0.2V) to match the asymmetric-bias range.
    """
    set_var(ws, tau_var, "0")
    probe_nodes = ["OUT_PAD", "OUT_REP", "Vin_ILEQ0", "Vrep_ILEQ0",
                   "Vin_ILEQ1", "Vrep_ILEQ1", "Vin_ILEQ", "Vrep_ILEQ",
                   "D_Out", "DB_Out"]
    # Use full range to capture asymmetric-bias topology
    sweep = [-0.20, 0.0, 0.20]
    samples = {n: [] for n in probe_nodes}

    for vos in sweep:
        set_var(ws, vos_var, f"{vos:.6e}")
        run_tran(ws, sess)
        for n in probe_nodes:
            v = read_v_tran(ws, n, t_meas_s)
            samples[n].append(v)

    spans = {}
    for n, arr in samples.items():
        vals = [x for x in arr if x is not None]
        spans[n] = (max(vals) - min(vals)) if len(vals) >= 2 else None

    max_span = max([s for s in spans.values() if s is not None], default=0.0)
    return {
        "samples": samples,
        "spans": spans,
        "max_span": max_span,
        "bound": max_span > 1e-4,
    }


def read_design_vars(ws) -> dict[str, str]:
    raw = safe_eval(ws, "asiGetDesignVarList(asiGetCurrentSession())")
    out: dict[str, str] = {}
    if isinstance(raw, list):
        for p in raw:
            if isinstance(p, (list, tuple)) and len(p) >= 2:
                out[str(p[0])] = str(p[1])
    return out


def choose_var(vars_now: dict[str, str], candidates: list[str]) -> str | None:
    for c in candidates:
        if c in vars_now:
            return c
    return None


def binary_search_vos(
    ws,
    sess,
    tau_var: str,
    vos_var: str,
    tau_s: float,
    t_meas_s: float,
    vos_lo: float,
    vos_hi: float,
    max_iter: int,
    tol_v: float,
):
    set_var(ws, tau_var, f"{tau_s:.6e}")

    lo = vos_lo
    hi = vos_hi
    best = None

    for _ in range(max_iter):
        mid = 0.5 * (lo + hi)
        set_var(ws, vos_var, f"{mid:.6e}")
        run_tran(ws, sess)

        d_out = read_v_tran(ws, "D_Out", t_meas_s)
        db_out = read_v_tran(ws, "DB_Out", t_meas_s)
        if d_out is None or db_out is None:
            # Keep the latest valid point instead of failing the whole tau sample.
            break

        diff = d_out - db_out
        best = {
            "vos": mid,
            "d_out": d_out,
            "db_out": db_out,
            "diff": diff,
        }

        if abs(diff) < tol_v:
            break

        if diff > 0:
            hi = mid
        else:
            lo = mid

    return best


def main():
    ap = argparse.ArgumentParser(description="ISF metastable offset search automation")
    ap.add_argument("--mode", choices=["quick", "full"], default="quick")
    ap.add_argument("--tau-var", default="tau_var")
    ap.add_argument("--vos-var", default="vos_var")
    ap.add_argument("--stop", default="2n")
    ap.add_argument("--eval-time", default="1n")
    ap.add_argument("--vos-lo", type=float, default=-50e-3)
    ap.add_argument("--vos-hi", type=float, default=50e-3)
    ap.add_argument("--tol", type=float, default=1e-3)
    args = ap.parse_args()

    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()

    # Flush Cadence netlist cache so topology/variable changes are picked up immediately
    safe_eval(ws, "asiGenerateNetlist(asiGetCurrentSession())")

    vars_now = read_design_vars(ws)
    result = {
        "mode": args.mode,
        "design_variables": vars_now,
    }

    tau_var = args.tau_var if args.tau_var in vars_now else choose_var(vars_now, ["tau", "TAU", "t_delay", "tau_step", "Tau"])
    vos_var = args.vos_var if args.vos_var in vars_now else choose_var(vars_now, ["V_os", "Vos", "VOS", "vos", "V_offset"])

    t_meas_s = parse_si_time(args.eval_time)

    # Tau sweep setup
    if args.mode == "quick":
        # Empirically stable tau points for the current bench.
        tau_ps = np.array([-40, -10, 5, 10, 15, 20, 25, 30], dtype=float)
        max_iter = 8
    else:
        tau_ps = np.arange(-40, 41, 2)   # ISSCC-style dense sweep
        max_iter = 14

    tau_sweep = tau_ps * 1e-12

    print("\n=== ISF Metastable Search ===")
    print(f"mode={args.mode}, tau_var={tau_var}, vos_var={vos_var}")
    print(f"tau points={len(tau_sweep)}, eval_time={args.eval_time}")

    if tau_var is None or vos_var is None:
        blockers = []
        if tau_var is None:
            blockers.append("Missing design variable: tau (step-to-clock delay).")
        if vos_var is None:
            blockers.append("Missing design variable: V_os (series input offset for metastable search).")

        print("\nBLOCKED: testbench does not expose required ISF variables.")
        for b in blockers:
            print(f"  - {b}")
        print("\nPlease add both variables to ADE design variables and bind them in schematic sources.")

        result["status"] = "BLOCKED_MISSING_VARIABLES"
        result["blockers"] = blockers
        out = ROOT / f"isf_metastable_{args.mode}.json"
        out.write_text(json.dumps(result, indent=2), encoding="utf-8")
        print(f"Result -> {out}")
        return

    rows = []
    missing = []

    # Sanity: try one run before loop
    set_var(ws, tau_var, "0")
    set_var(ws, vos_var, "0")
    run_tran(ws, sess, stop_time=args.stop)
    d0 = read_v_tran(ws, "D_Out", t_meas_s)
    db0 = read_v_tran(ws, "DB_Out", t_meas_s)
    if d0 is None or db0 is None:
        missing.append("D_Out/DB_Out tran probe failed")

    pre = vos_binding_precheck(ws, sess, tau_var=tau_var, vos_var=vos_var, t_meas_s=t_meas_s)
    result["vos_binding_precheck"] = pre
    if not pre["bound"]:
        print("\nBLOCKED: V_os does not affect observed transient nodes (offset source not coupled).")
        print("Please reconnect V_os in series with the actual input path (before sampling front-end).")
        result["status"] = "BLOCKED_VOS_NOT_COUPLED"
        out = ROOT / f"isf_metastable_{args.mode}.json"
        out.write_text(json.dumps(result, indent=2), encoding="utf-8")
        print(f"Result -> {out}")
        return

    for tau_s in tau_sweep:
        r = binary_search_vos(
            ws=ws,
            sess=sess,
            tau_var=tau_var,
            vos_var=vos_var,
            tau_s=tau_s,
            t_meas_s=t_meas_s,
            vos_lo=args.vos_lo,
            vos_hi=args.vos_hi,
            max_iter=max_iter,
            tol_v=args.tol,
        )

        if r is None:
            rows.append({"tau_s": float(tau_s), "ok": False})
            print(f"tau={tau_s*1e12:+6.1f} ps -> FAILED")
        else:
            rows.append({
                "tau_s": float(tau_s),
                "ok": True,
                "V_MS": float(r["vos"]),
                "D_Out": float(r["d_out"]),
                "DB_Out": float(r["db_out"]),
                "diff": float(r["diff"]),
            })
            print(f"tau={tau_s*1e12:+6.1f} ps -> V_MS={r['vos']*1e3:+7.3f} mV, diff={r['diff']:+.4e} V")

    result["rows"] = rows
    result["missing"] = missing

    ok_rows = [r for r in rows if r.get("ok")]
    if len(ok_rows) >= 3:
        tau = np.array([r["tau_s"] for r in ok_rows], dtype=float)
        vms = np.array([r["V_MS"] for r in ok_rows], dtype=float)

        # Normalize SSF to [0,1] based on observed range.
        vmin, vmax = float(np.min(vms)), float(np.max(vms))
        if abs(vmax - vmin) < 1e-12:
            ssf = np.zeros_like(vms)
        else:
            ssf = (vms - vmin) / (vmax - vmin)

        # ISF approx by derivative dSSF/dtau
        order = np.argsort(tau)
        tau = tau[order]
        ssf = ssf[order]
        isf = np.gradient(ssf, tau)

        # Aperture width containing 80% area
        if hasattr(np, "trapezoid"):
            area = np.trapezoid(np.abs(isf), tau)
        else:
            area = np.trapz(np.abs(isf), tau)
        if area > 0:
            cdf = np.cumsum(np.abs(isf))
            cdf = cdf / cdf[-1]
            i10 = int(np.argmin(np.abs(cdf - 0.1)))
            i90 = int(np.argmin(np.abs(cdf - 0.9)))
            aperture_80 = float(tau[i90] - tau[i10])
        else:
            aperture_80 = None

        # FFT to frequency response
        dt = float(np.mean(np.diff(tau)))
        spec = np.fft.rfft(isf - np.mean(isf))
        freq = np.fft.rfftfreq(len(isf), d=dt)
        mag = np.abs(spec)
        mag_db = 20 * np.log10(np.maximum(mag, 1e-18))

        def pick_at(f_hz: float):
            idx = int(np.argmin(np.abs(freq - f_hz)))
            return float(mag_db[idx])

        dc_db = float(mag_db[0])
        g28 = pick_at(28e9)
        delta_28 = g28 - dc_db

        result["derived"] = {
            "tau_s": tau.tolist(),
            "VMS_V": vms[order].tolist(),
            "SSF_norm": ssf.tolist(),
            "ISF_norm": isf.tolist(),
            "aperture_80_s": aperture_80,
            "fft_freq_hz": freq.tolist(),
            "fft_mag_db": mag_db.tolist(),
            "dc_db": dc_db,
            "gain_28g_db": g28,
            "delta_28g_db": float(delta_28),
        }

        # Plot 3-panel output
        fig, axes = plt.subplots(3, 1, figsize=(10, 11), sharex=False)

        axes[0].plot(tau * 1e12, ssf, "b-o", ms=4)
        axes[0].set_title("SSF_norm vs tau")
        axes[0].set_ylabel("SSF_norm")
        axes[0].grid(True, alpha=0.3)

        axes[1].plot(tau * 1e12, isf, "g-o", ms=4)
        axes[1].set_title("ISF_norm (d/dtau SSF)")
        axes[1].set_ylabel("ISF")
        axes[1].grid(True, alpha=0.3)

        axes[2].plot(freq / 1e9, mag_db, "r-")
        axes[2].axvline(28, color="gray", ls="--", lw=1)
        axes[2].set_xlim(0, 60)
        axes[2].set_title("FFT(ISF) Frequency Response")
        axes[2].set_xlabel("Frequency (GHz)")
        axes[2].set_ylabel("Magnitude (dB)")
        axes[2].grid(True, alpha=0.3)

        png = ROOT / f"isf_metastable_{args.mode}.png"
        plt.tight_layout()
        plt.savefig(png, dpi=150, bbox_inches="tight")
        plt.close()

        result["plot"] = str(png)
        print(f"\nDerived: aperture_80={aperture_80}, delta_28g_db={delta_28:+.3f} dB")
        print(f"Plot -> {png}")
    else:
        print("\nNot enough successful tau points to derive SSF/ISF/FFT.")

    out = ROOT / f"isf_metastable_{args.mode}.json"
    out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"Result -> {out}")


if __name__ == "__main__":
    main()
