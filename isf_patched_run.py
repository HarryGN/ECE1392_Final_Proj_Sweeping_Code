"""
Patch V24.vdc from "vos_var" → "0" IN MEMORY (no schematic save),
regenerate netlist, and run the full ISF binary search.

This fixes the V24 coupling bug where both Vin_ILEQ and Vrep_ILEQ
were tracking vos_var equally, producing zero differential.

After all sims, V24.vdc is restored to "vos_var" in memory.
The saved schematic on disk is NEVER touched.
"""
from __future__ import annotations
import argparse
import json
import time
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
LIB  = "harry_guan_ece1392_2026"
CELL = "tb_SBD_top"


def E(ws, expr: str):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"__error__": str(ex)}


def is_ok(v) -> bool:
    return v is not None and not isinstance(v, dict) and v != "nil"


def parse_si(s: str) -> float:
    s = s.strip().lower()
    scale = {"f": 1e-15, "p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3, "": 1.0}
    return float(s[:-1]) * scale[s[-1]] if s[-1].isalpha() else float(s)


def set_var(ws, name: str, value: str):
    E(ws, f'asiSetDesignVarVal(asiGetCurrentSession() "{name}" "{value}")')


def get_var(ws, name: str):
    return E(ws, f'asiGetDesignVarVal(asiGetCurrentSession() "{name}")')


def run_tran(ws, sess, regen=True):
    """Run transient simulation. Set regen=False to skip netlist regeneration."""
    if regen:
        E(ws, "asiGenerateNetlist(asiGetCurrentSession())")
    ws["asiRunSimulation"](sess)
    for _ in range(35):
        p = E(ws, 'value(v("D_Out" ?result "tran") 1n)')
        if is_ok(p):
            return True
        time.sleep(0.25)
    return False


def probe(ws, node: str, t_s: float):
    v = E(ws, f'value(v("{node}" ?result "tran") {t_s:.6e})')
    if is_ok(v):
        try:
            return float(str(v))
        except Exception:
            return None
    return None


def patch_v24(ws, cv_var_name: str, new_val: str):
    """Change V24.vdc to new_val on the scheme opened as SKILL global gCvISF."""
    r = E(ws, f'''
let((inst cdf)
  inst = dbFindInstByName({cv_var_name} "V24")
  if(inst then
    cdf = cdfGetInstCDF(inst)
    if(cdf then
      cdf~>vdc~>value = "{new_val}"
      "OK"
    else "NO_CDF"
    )
  else "INST_NOT_FOUND"
  )
)
''')
    return r


def binary_search_vos(ws, sess, tau_var, vos_var, tau_s, t_meas_s,
                      vos_lo, vos_hi, max_iter, tol_v):
    set_var(ws, tau_var, f"{tau_s:.6e}")
    lo, hi = vos_lo, vos_hi
    best = None
    for _ in range(max_iter):
        mid = 0.5 * (lo + hi)
        set_var(ws, vos_var, f"{mid:.6e}")
        # Skip regen — netlist already patched once; vos_var changes only V23 now
        run_tran(ws, sess, regen=True)
        d  = probe(ws, "D_Out",  t_meas_s)
        db = probe(ws, "DB_Out", t_meas_s)
        if d is None or db is None:
            break
        diff = d - db
        best = {"vos": mid, "d_out": d, "db_out": db, "diff": diff}
        if abs(diff) < tol_v:
            break
        if diff > 0:
            hi = mid
        else:
            lo = mid
    return best


def precheck_vos(ws, sess, tau_var, vos_var, t_meas_s):
    """Quick coupling check: probe D_Out and Vrep_ILEQ0 at vos=-0.2, 0, +0.2."""
    set_var(ws, tau_var, "0")
    results = []
    for vos in [-0.2, 0.0, 0.2]:
        set_var(ws, vos_var, f"{vos:.6f}")
        run_tran(ws, sess, regen=True)
        vrep  = probe(ws, "Vrep_ILEQ0", 0)
        vin   = probe(ws, "Vin_ILEQ0",  0)
        dout  = probe(ws, "D_Out",  t_meas_s)
        dbout = probe(ws, "DB_Out", t_meas_s)
        diff_gate = (vrep - vin) if (vrep is not None and vin is not None) else None
        diff_out  = (dout - dbout) if (dout is not None and dbout is not None) else None
        results.append({
            "vos": vos, "Vrep_DC": vrep, "Vin_DC": vin,
            "diff_gate_DC": diff_gate,
            "D_Out_at_eval": dout, "DB_Out_at_eval": dbout,
            "diff_out_at_eval": diff_out
        })
        print(f"  precheck vos={vos:+.1f}: Vrep@t0={vrep:.4f}V Vin@t0={vin:.4f}V  "
              f"gate_diff={diff_gate:.4f}V  out_diff@{t_meas_s*1e12:.0f}ps={diff_out:.4f}V")
    # Check if output diff changes sign across vos sweep
    ods = [r["diff_out_at_eval"] for r in results if r["diff_out_at_eval"] is not None]
    sign_flip = len(ods) >= 2 and (max(ods) > 0 and min(ods) < 0)
    gds = [r["diff_gate_DC"] for r in results if r["diff_gate_DC"] is not None]
    gate_span = (max(gds) - min(gds)) if gds else 0.0
    print(f"  gate_diff span across vos: {gate_span*1e3:.1f} mV  |  out_diff sign_flip: {sign_flip}")
    return results, sign_flip, gate_span


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["quick", "full"], default="full")
    ap.add_argument("--tau-var", default="tau_var")
    ap.add_argument("--vos-var", default="vos_var")
    ap.add_argument("--eval-time", default="130p")
    ap.add_argument("--vos-lo", type=float, default=-0.2)
    ap.add_argument("--vos-hi", type=float, default=0.2)
    ap.add_argument("--tol",    type=float, default=1e-3)
    args = ap.parse_args()

    ws   = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()
    t_meas = parse_si(args.eval_time)
    tau_var = args.tau_var
    vos_var = args.vos_var

    print(f"=== ISF (V24-patched) mode={args.mode} eval={args.eval_time} "
          f"vos=[{args.vos_lo},{args.vos_hi}] ===")

    # -------------------------------------------------------
    # STEP 1: Open schematic in append mode, patch V24.vdc → "0"
    # -------------------------------------------------------
    print("\n--- Patching V24.vdc → 0 in memory ---")
    cv_r = E(ws, f'setq(gCvISF dbOpenCellViewByType("{LIB}" "{CELL}" "schematic" "schematic" "a"))')
    print(f"  CellView (a): {cv_r}")

    # Read original value
    orig_v24 = E(ws, 'let((inst cdf) inst=dbFindInstByName(gCvISF "V24") cdf=cdfGetInstCDF(inst) if(cdf then cdf~>vdc~>value else "ERR"))')
    print(f"  V24.vdc original: {orig_v24}")

    # Patch to "0"
    patch_result = patch_v24(ws, "gCvISF", "0")
    print(f"  patch V24→0: {patch_result}")

    # Verify
    new_v24 = E(ws, 'let((inst cdf) inst=dbFindInstByName(gCvISF "V24") cdf=cdfGetInstCDF(inst) if(cdf then cdf~>vdc~>value else "ERR"))')
    print(f"  V24.vdc after patch: {new_v24}")

    if new_v24 != "0":
        print("  WARNING: Patch may not have been applied. Continuing anyway...")

    # -------------------------------------------------------
    # STEP 2: Regenerate netlist (captures V24=0)
    # -------------------------------------------------------
    print("\n--- Regenerating netlist with patched V24 ---")
    E(ws, "asiGenerateNetlist(asiGetCurrentSession())")
    time.sleep(1)
    print("  Netlist regenerated.")

    # -------------------------------------------------------
    # STEP 3: Precheck - verify differential topology is correct
    # -------------------------------------------------------
    print(f"\n--- Precheck: vos differential coupling @ t=0 ---")
    pre_results, sign_flip, gate_span = precheck_vos(ws, sess, tau_var, vos_var, t_meas)

    if gate_span < 1e-3 and not sign_flip:
        print("\n  STILL FLAT. V24 patch may not have been applied correctly. Checking netlist...")
        # Try to diagnose via netlist
        E(ws, 'system("grep -i V24 /nfs/ug/homes-0/g/guanhao7/simulation/harry_guan_ece1392_2026/tb_SBD_top/maestro/results/maestro/ExplorerRun.0/1/harry_guan_ece1392_2026_tb_SBD_top_1/netlist/netlist > /tmp/v24_nl.txt 2>&1")')
        time.sleep(0.5)
        v24_nl = E(ws, 'let((fp ln r) fp=infile("/tmp/v24_nl.txt") r="" if(fp then while(ln=gets(fp) r=strcat(r ln)) close(fp)) r)')
        print(f"  Netlist V24 line: {v24_nl}")
    else:
        print(f"\n  DIFFERENTIAL COUPLING CONFIRMED: gate span = {gate_span*1000:.1f} mV")

    # -------------------------------------------------------
    # STEP 4: Full ISF sweep
    # -------------------------------------------------------
    tau_ps = np.arange(-40, 41, 2) if args.mode == "full" else np.array([-30, -10, 0, 10, 30], dtype=float)
    tau_sweep = tau_ps * 1e-12
    max_iter = 14 if args.mode == "full" else 10

    print(f"\n=== ISF Sweep: {len(tau_sweep)} tau points, max_iter={max_iter} ===")
    rows = []

    for tau_s in tau_sweep:
        r = binary_search_vos(
            ws=ws, sess=sess,
            tau_var=tau_var, vos_var=vos_var,
            tau_s=tau_s, t_meas_s=t_meas,
            vos_lo=args.vos_lo, vos_hi=args.vos_hi,
            max_iter=max_iter, tol_v=args.tol
        )
        if r is None:
            rows.append({"tau_s": float(tau_s), "ok": False})
            print(f"tau={tau_s*1e12:+6.1f} ps -> FAILED")
        else:
            rows.append({"tau_s": float(tau_s), "ok": True,
                         "V_MS": r["vos"], "D_Out": r["d_out"],
                         "DB_Out": r["db_out"], "diff": r["diff"]})
            print(f"tau={tau_s*1e12:+6.1f} ps -> V_MS={r['vos']*1e3:+7.3f} mV  diff={r['diff']:+.4e} V")

    # -------------------------------------------------------
    # STEP 5: Restore V24.vdc → original ("vos_var")
    # -------------------------------------------------------
    print("\n--- Restoring V24.vdc → vos_var ---")
    patch_v24(ws, "gCvISF", str(orig_v24))
    restored = E(ws, 'let((inst cdf) inst=dbFindInstByName(gCvISF "V24") cdf=cdfGetInstCDF(inst) if(cdf then cdf~>vdc~>value else "ERR"))')
    print(f"  V24.vdc restored to: {restored}")
    # Close WITHOUT saving
    E(ws, 'dbClose(gCvISF)')
    print("  CellView closed (not saved to disk).")

    # -------------------------------------------------------
    # STEP 6: Compute SSF / ISF / FFT
    # -------------------------------------------------------
    ok_rows = [r for r in rows if r.get("ok")]
    result = {"rows": rows, "ok_count": len(ok_rows)}

    if len(ok_rows) < 3:
        print("\nInsufficient valid tau points for ISF computation.")
        (ROOT / "isf_patched.json").write_text(json.dumps(result, indent=2))
        return

    tau  = np.array([r["tau_s"] for r in ok_rows])
    vms  = np.array([r["V_MS"] for r in ok_rows])

    vmin, vmax = float(np.min(vms)), float(np.max(vms))
    print(f"\n  V_MS range: {vmin*1e3:.2f} mV → {vmax*1e3:.2f} mV  (span={abs(vmax-vmin)*1e3:.2f} mV)")

    ssf = (vms - vmin) / (vmax - vmin) if abs(vmax - vmin) > 1e-12 else np.zeros_like(vms)

    order = np.argsort(tau)
    tau_s = tau[order]
    ssf_s = ssf[order]
    isf   = np.gradient(ssf_s, tau_s)

    # Aperture (80% energy width)
    if hasattr(np, "trapezoid"):
        area = np.trapezoid(np.abs(isf), tau_s)
    else:
        area = np.trapz(np.abs(isf), tau_s)

    if area > 0:
        cdf = np.cumsum(np.abs(isf)) / np.sum(np.abs(isf))
        i10 = int(np.argmin(np.abs(cdf - 0.1)))
        i90 = int(np.argmin(np.abs(cdf - 0.9)))
        aperture_80 = float(tau_s[i90] - tau_s[i10])
    else:
        aperture_80 = 0.0

    # FFT of ISF
    N   = len(isf)
    dt  = float(np.mean(np.diff(tau_s))) if N > 1 else 2e-12
    fft_vals = np.abs(np.fft.rfft(isf, n=max(N, 256)))
    freqs    = np.fft.rfftfreq(max(N, 256), d=dt)
    freq_ghz = freqs * 1e-9

    # 28 GHz peaking
    idx_28g = int(np.argmin(np.abs(freq_ghz - 28.0)))
    idx_dc  = 0
    dc_val  = fft_vals[0] if fft_vals[0] > 0 else 1e-12
    delta_28g_db = float(20 * np.log10(fft_vals[idx_28g] / dc_val))

    print(f"\n=== ISF Results ===")
    print(f"  Aperture (80% energy): {aperture_80*1e12:.1f} ps")
    print(f"  28 GHz peaking:        {delta_28g_db:+.2f} dB")

    result.update({
        "aperture_80_ps": aperture_80 * 1e12,
        "delta_28g_db":   delta_28g_db,
        "V_MS_min_mV":    vmin * 1e3,
        "V_MS_max_mV":    vmax * 1e3,
    })

    # -------------------------------------------------------
    # STEP 7: Plot
    # -------------------------------------------------------
    fig, axes = plt.subplots(3, 1, figsize=(10, 12))

    axes[0].plot(tau_s * 1e12, vms[order] * 1e3, "bo-", lw=1.5)
    axes[0].set(xlabel="τ (ps)", ylabel="V_MS (mV)", title="SSF: Metastable Offset vs τ")
    axes[0].grid(True)
    axes[0].axhline(0, color="k", lw=0.5)

    axes[1].plot(tau_s * 1e12, isf, "r-o", lw=1.5)
    axes[1].set(xlabel="τ (ps)", ylabel="ISF (dV_MS/dτ) [V/s]", title="ISF ≈ dV_MS/dτ")
    axes[1].grid(True)

    axes[2].plot(freq_ghz, 20 * np.log10(fft_vals / dc_val + 1e-12), "g-", lw=1.5)
    axes[2].axvline(28, color="r", lw=1, ls="--", label=f"28 GHz: {delta_28g_db:+.1f} dB")
    axes[2].set(xlabel="Frequency (GHz)", ylabel="Magnitude (dB)", title="ISF FFT Spectrum")
    axes[2].set_xlim([0, 60])
    axes[2].legend()
    axes[2].grid(True)

    plt.tight_layout()
    plot_path = ROOT / "isf_patched.png"
    plt.savefig(plot_path, dpi=150)
    plt.close()

    json_path = ROOT / "isf_patched.json"
    json_path.write_text(json.dumps(result, indent=2))

    print(f"\nPlot → {plot_path}")
    print(f"JSON → {json_path}")


if __name__ == "__main__":
    main()
