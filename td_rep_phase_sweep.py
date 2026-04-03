"""
Phase Alignment Sweep — Replica TX Echo Cancellation
=====================================================
Goal: Find td_rep that minimizes ptop( clip(Vb - Vd, t_start, t_end) )

Strategy:
  1. Identify PRBS source driving Replica TX (V3 or V5 in tb_SBD_top)
  2. Set that source's 'td' param to reference design variable 'td_rep'
  3. Add td_rep to ADE if not present
  4. Sweep td_rep from --lo to --hi in --step increments
  5. At each point: sample Vb and Vd at N points in [t_start, t_end]
     and compute ptop = max(Vb-Vd) - min(Vb-Vd)
  6. Report optimal td_rep and plot full sweep curve

Usage:
  python td_rep_phase_sweep.py                          (default: -10p to +10p, 0.5p step)
  python td_rep_phase_sweep.py --lo 0p --hi 15p         (absolute delay range)
  python td_rep_phase_sweep.py --lo -10p --hi 10p --step 0.25p  (finer sweep)
"""
from __future__ import annotations

import argparse, json, time
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from pathlib import Path
from skillbridge import Workspace

ROOT    = Path(r"d:/ECE1392/Final_Proj")
OUT_JSON = ROOT / "td_rep_phase_result.json"
OUT_PNG  = ROOT / "td_rep_phase_sweep.png"

# Measurement window: evaluate from t_start to t_end
T_START_S = 2e-9   # clip start (2ns — after PRBS startup transient)
T_END_S   = 10e-9  # clip end  (10ns — before sim end)
N_SAMPLES = 161    # number of time samples for ptop calculation

# PRBS period at 112 Gb/s ≈ 8.93 ps
PRBS_UI_S = 8.928e-12


def E(ws, expr: str):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"__error__": str(ex)}


def is_ok(v):
    return v is not None and not isinstance(v, dict) and v != "nil"


def parse_si(s: str) -> float:
    s = s.strip().lower()
    scale = {"f": 1e-15, "p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3, "": 1.0}
    return float(s[:-1]) * scale[s[-1]] if s[-1].isalpha() else float(s)


def set_ade_var(ws, name: str, value: str):
    E(ws, f'asiSetDesignVarVal(asiGetCurrentSession() "{name}" "{value}")')


def add_ade_var_if_missing(ws, name: str, default: str):
    """Add a new design variable to ADE if it doesn't already exist."""
    vars_raw = E(ws, "asiGetDesignVarList(asiGetCurrentSession())")
    existing = {}
    if isinstance(vars_raw, list):
        for p in vars_raw:
            if isinstance(p, (list, tuple)) and len(p) >= 2:
                existing[str(p[0])] = str(p[1])
    if name not in existing:
        E(ws, f'asiAddDesignVar(asiGetCurrentSession() "{name}" "{default}")')
        print(f"  Added ADE variable: {name} = {default}")
    else:
        print(f"  ADE variable exists: {name} = {existing[name]}")
    return name in existing or True


def setup_rep_src_delay(ws, td_rep_varname: str) -> str | None:
    """
    Find the Replica TX PRBS source and set its td param to reference td_rep_varname.
    Returns the instance name that was patched, or None if not found.
    """
    # Get writable cellview
    cv = ws.db.open_cell_view_by_type(
        "harry_guan_ece1392_2026", "tb_SBD_top", "schematic", "schematic", "a"
    )
    if cv is None:
        print("  ERROR: Cannot open schematic for editing")
        return None

    print("  Scanning vsource instances for Replica TX PRBS...")
    candidates = []
    for inst in cv.instances:
        name = inst.name
        if not name.startswith("V"):
            continue
        master = inst.master
        if master is None:
            continue
        cell = master.cell_name
        if cell not in ("vsource", "vdc", "vpulse"):
            continue
        cdf = ws.cdf.get_inst_c_d_f(inst)
        if cdf is None:
            continue
        # Print all vsource params to help identify the Replica TX source
        try:
            src_type = cdf.src_type.value if hasattr(cdf, 'src_type') else "?"
        except Exception:
            src_type = "?"
        try:
            td_val = cdf.td.value
        except Exception:
            td_val = None
        try:
            per_prbs = cdf.per_prbs.value if hasattr(cdf, 'per_prbs') else None
        except Exception:
            per_prbs = None

        print(f"    {name} ({cell}): srcType={src_type}, td={td_val!r}, perPrbs={per_prbs!r}")
        if cell == "vsource":
            candidates.append((name, inst, cdf, td_val))

    if not candidates:
        ws.db.close(cv)
        return None

    # If only one vsource exists without a td expression, that's likely the Replica PRBS
    # If multiple, pick the one WITHOUT td_clk and WITHOUT tau_var (those are for other purposes)
    patched = None
    for name, inst, cdf, td_val in candidates:
        # Skip if td already references known variables
        if td_val and any(kw in str(td_val) for kw in ["td_clk", "tau_var", td_rep_varname]):
            print(f"    Skipping {name} (td already set to {td_val!r})")
            continue
        # This is our candidate
        print(f"\n  -> Patching {name}.td = '{td_rep_varname}' (was: {td_val!r})")
        try:
            cdf.td.value = td_rep_varname
            patched = name
        except Exception as e:
            print(f"    ERROR patching {name}: {e}")
        break   # patch only the first candidate

    if patched:
        ws.db.save(cv)
        print(f"  Saved schematic. {patched}.td = '{td_rep_varname}'")
    else:
        print("  WARNING: Could not identify and patch Replica TX source td param")

    ws.db.close(cv)
    return patched


def run_tran(ws, sess, stop_time_s: float = 12e-9) -> bool:
    """Regenerate netlist and run tran. No asiChangeAnalysis (corrupts session)."""
    E(ws, "asiGenerateNetlist(asiGetCurrentSession())")
    ws["asiRunSimulation"](sess)
    # Poll for waveform availability on Vb or Vd
    for _ in range(40):
        probe = E(ws, f'value(v("Vb" ?result "tran") {stop_time_s*0.8:.6e})')
        if is_ok(probe):
            return True
        probe2 = E(ws, f'value(v("D_Out" ?result "tran") {stop_time_s*0.8:.6e})')
        if is_ok(probe2):
            return True
        time.sleep(0.3)
    return False


def measure_ptop(ws, t_start: float, t_end: float, n_samples: int) -> dict:
    """
    Sample Vb and Vd at n_samples points in [t_start, t_end].
    Return ptop = max(diff) - min(diff), plus the diff waveform.
    """
    times = np.linspace(t_start, t_end, n_samples)
    vb_arr = []
    vd_arr = []

    for t in times:
        vb = E(ws, f'value(v("Vb" ?result "tran") {t:.6e})')
        vd = E(ws, f'value(v("Vd" ?result "tran") {t:.6e})')
        try:
            vb_v = float(str(vb)) if is_ok(vb) else None
            vd_v = float(str(vd)) if is_ok(vd) else None
        except Exception:
            vb_v = vd_v = None
        vb_arr.append(vb_v)
        vd_arr.append(vd_v)

    # Filter valid pairs
    diff = []
    for vb, vd in zip(vb_arr, vd_arr):
        if vb is not None and vd is not None:
            diff.append(vb - vd)

    if len(diff) < 4:
        return {"ptop": None, "n_valid": len(diff), "success": False}

    diff_arr = np.array(diff)
    ptop = float(np.max(diff_arr) - np.min(diff_arr))
    return {
        "ptop": ptop,
        "diff_mean": float(np.mean(diff_arr)),
        "diff_max": float(np.max(diff_arr)),
        "diff_min": float(np.min(diff_arr)),
        "n_valid": len(diff),
        "success": True,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lo",   default="-10p",  help="td_rep sweep start (e.g. -10p)")
    ap.add_argument("--hi",   default="+10p",  help="td_rep sweep end (e.g. +10p)")
    ap.add_argument("--step", default="0.5p",  help="td_rep sweep step (e.g. 0.5p)")
    ap.add_argument("--var",  default="td_rep", help="Design variable name")
    ap.add_argument("--t-start", default="2n",  help="Clip window start for ptop")
    ap.add_argument("--t-end",   default="10n", help="Clip window end for ptop")
    ap.add_argument("--no-patch", action="store_true",
                    help="Skip schematic patching (if td already references td_rep)")
    args = ap.parse_args()

    lo_s   = parse_si(args.lo)
    hi_s   = parse_si(args.hi)
    step_s = parse_si(args.step)
    t_start_s = parse_si(args.t_start)
    t_end_s   = parse_si(args.t_end)
    varname   = args.var

    # Build sweep points
    n_pts = int(round((hi_s - lo_s) / step_s)) + 1
    td_sweep = np.linspace(lo_s, hi_s, n_pts)

    print("\n" + "="*72)
    print("Replica TX Phase Alignment Sweep — Echo Cancellation")
    print("="*72)
    print(f"  Variable  : {varname}")
    print(f"  Range     : {lo_s*1e12:+.1f} ps  to  {hi_s*1e12:+.1f} ps")
    print(f"  Step      : {step_s*1e12:.2f} ps")
    print(f"  Points    : {n_pts}")
    print(f"  Window    : clip( Vb-Vd, {t_start_s*1e9:.1f}ns, {t_end_s*1e9:.1f}ns )")
    print(f"  Metric    : ptop = max(Vb-Vd) - min(Vb-Vd)")
    print("="*72)

    ws   = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()

    # Step 1: Ensure td_rep ADE variable exists
    print(f"\n[1] Setting up ADE variable '{varname}' ...")
    add_ade_var_if_missing(ws, varname, "0")

    # Step 2: Patch schematic source
    if not args.no_patch:
        print(f"\n[2] Patching Replica TX PRBS source to use '{varname}' as delay ...")
        patched = setup_rep_src_delay(ws, varname)
        if patched is None:
            print("    Continuing without confirming patch (may already be set or needs manual setup)")
        # Regenerate netlist with patched source
        E(ws, "asiGenerateNetlist(asiGetCurrentSession())")
        time.sleep(0.5)
    else:
        print(f"\n[2] Skipping patch (--no-patch specified)")

    # Step 3: Sanity check — run one sim at td=0 and check Vb/Vd are readable
    print(f"\n[3] Sanity check at {varname}=0 ...")
    set_ade_var(ws, varname, "0")
    ok = run_tran(ws, sess, t_end_s * 1.2)
    m0 = measure_ptop(ws, t_start_s, t_end_s, n_samples=21)
    print(f"    Vb-Vd ptop @td=0: {m0['ptop']*1e3:.2f} mV  (n_valid={m0['n_valid']})")
    if not m0["success"]:
        print("    WARNING: Could not read Vb/Vd. Check node names in schematic.")
        print("    Continuing sweep anyway — will report FAIL for unreachable nodes.")

    # Step 4: Main sweep
    print(f"\n[4] Running {n_pts}-point sweep ...")
    results = []

    for i, td_s in enumerate(td_sweep):
        set_ade_var(ws, varname, f"{td_s:.6e}")
        ok = run_tran(ws, sess, t_end_s * 1.2)

        if not ok:
            print(f"  {varname}={td_s*1e12:+7.2f}ps  TIMEOUT")
            results.append({"td_s": float(td_s), "success": False})
            continue

        m = measure_ptop(ws, t_start_s, t_end_s, n_samples=N_SAMPLES)
        row = {"td_s": float(td_s), **m}
        results.append(row)

        if m["success"]:
            marker = ""
            ptop_mv = m["ptop"] * 1e3
            print(f"  {varname}={td_s*1e12:+7.2f}ps  ptop={ptop_mv:7.3f}mV  "
                  f"mean={m['diff_mean']*1e3:+7.3f}mV{marker}")
        else:
            print(f"  {varname}={td_s*1e12:+7.2f}ps  FAIL (only {m['n_valid']} valid samples)")

    # Step 5: Find optimal
    ok_rows = [r for r in results if r.get("success") and r.get("ptop") is not None]

    print("\n" + "="*72)
    print("RESULTS")
    print("="*72)

    optimal = None
    if ok_rows:
        optimal = min(ok_rows, key=lambda r: r["ptop"])
        print(f"\n  [OPTIMAL] {varname} = {optimal['td_s']*1e12:+.2f} ps")
        print(f"  ptop(Vb-Vd) = {optimal['ptop']*1e3:.4f} mV  (minimized)")
        print(f"  mean(Vb-Vd) = {optimal['diff_mean']*1e3:+.4f} mV")
        print(f"\n  Nearby points:")
        sorted_rows = sorted(ok_rows, key=lambda r: r["ptop"])
        for r in sorted_rows[:5]:
            print(f"    td={r['td_s']*1e12:+7.2f}ps  ptop={r['ptop']*1e3:.4f}mV")

        # Apply optimal value
        set_ade_var(ws, varname, f"{optimal['td_s']:.6e}")
        print(f"\n  Applied: {varname} = {optimal['td_s']*1e12:+.4f} ps")
    else:
        print("  No valid results — check that Vb and Vd nodes are accessible in tran.")

    # Step 6: Plot
    if ok_rows:
        td_ps  = [r["td_s"] * 1e12 for r in ok_rows]
        ptop_mv = [r["ptop"] * 1e3 for r in ok_rows]
        mean_mv = [r["diff_mean"] * 1e3 for r in ok_rows]

        fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(10, 7), sharex=True)

        ax1.plot(td_ps, ptop_mv, "b-o", ms=4, label="ptop(Vb-Vd)")
        if optimal:
            ax1.axvline(x=optimal["td_s"] * 1e12, color="red", ls="--", lw=1.5,
                        label=f"Optimal: td={optimal['td_s']*1e12:+.2f}ps")
            ax1.plot(optimal["td_s"] * 1e12, optimal["ptop"] * 1e3, "r*", ms=16)
        ax1.set_ylabel("ptop(Vb - Vd)  [mV]")
        ax1.set_title("Replica TX Phase Alignment — ptop vs td_rep")
        ax1.legend()
        ax1.grid(True, alpha=0.3)
        ax1.set_yscale("log")

        ax2.plot(td_ps, mean_mv, "g-o", ms=4, label="mean(Vb-Vd)")
        ax2.axhline(y=0, color="k", ls="--", lw=0.8)
        if optimal:
            ax2.axvline(x=optimal["td_s"] * 1e12, color="red", ls="--", lw=1.5)
        ax2.set_xlabel(f"{varname}  [ps]")
        ax2.set_ylabel("mean(Vb - Vd)  [mV]")
        ax2.set_title("DC Offset vs Delay")
        ax2.legend()
        ax2.grid(True, alpha=0.3)

        plt.tight_layout()
        plt.savefig(OUT_PNG, dpi=150, bbox_inches="tight")
        print(f"\n  Plot -> {OUT_PNG}")

    # Save JSON
    summary = {
        "variable": varname,
        "sweep_lo_ps": lo_s * 1e12,
        "sweep_hi_ps": hi_s * 1e12,
        "step_ps": step_s * 1e12,
        "window": {"t_start_ns": t_start_s * 1e9, "t_end_ns": t_end_s * 1e9},
        "optimal": optimal,
        "all_results": results,
    }
    with open(OUT_JSON, "w") as f:
        json.dump(summary, f, indent=2)
    print(f"  JSON -> {OUT_JSON}")
    print("="*72)


if __name__ == "__main__":
    main()
