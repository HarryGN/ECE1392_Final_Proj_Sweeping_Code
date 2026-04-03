"""
Step-1 Handshake Test: Verify that after Harry's topology change
(offset injected as Vrep_ILEQ bias = 0.4V + vos_var vs Vin_ILEQ fixed at 0.4V),
vos_var produces a measurable differential between the two gate nodes.

Actions:
  1. Force fresh netlist regeneration (flushes Cadence cache).
  2. Sweep vos_var = [-0.2, -0.1, 0, +0.1, +0.2].
  3. For each point: run tran, probe Vin_ILEQ*/Vrep_ILEQ* at t=130p.
  4. Report: diff = Vrep_ILEQx - Vin_ILEQx, confirm linear tracking.
  5. Also check tau effect at vos=0: sweep tau=[-20,0,+20]ps, probe D_Out@1n.
"""
from __future__ import annotations
import json, time
from pathlib import Path
from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
T_MEAS = 130e-12   # evaluate gate voltages at t=130ps (eval phase)
T_DOUT = 1e-9      # evaluate D_Out at t=1ns (settled)


def E(ws, expr: str):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"__error__": str(ex)}


def ok(v) -> bool:
    return v is not None and not isinstance(v, dict) and v != "nil"


def flt(v):
    try:
        return float(str(v))
    except Exception:
        return None


def set_var(ws, name, value):
    E(ws, f'asiSetDesignVarVal(asiGetCurrentSession() "{name}" "{value}")')


def run_sim(ws, sess):
    """Regenerate netlist then run simulation. No asiChangeAnalysis (known to corrupt session)."""
    E(ws, "asiGenerateNetlist(asiGetCurrentSession())")
    ws["asiRunSimulation"](sess)
    # Poll until waveform DB is ready
    for _ in range(30):
        p = E(ws, 'value(v("D_Out" ?result "tran") 1n)')
        if ok(p):
            return True
        time.sleep(0.25)
    return False


def probe(ws, node, t_s):
    v = E(ws, f'value(v("{node}" ?result "tran") {t_s:.6e})')
    return flt(v) if ok(v) else None


def read_vars(ws):
    raw = E(ws, "asiGetDesignVarList(asiGetCurrentSession())")
    out = {}
    if isinstance(raw, list):
        for p in raw:
            if isinstance(p, (list, tuple)) and len(p) >= 2:
                out[str(p[0])] = str(p[1])
    return out


def main():
    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()

    # --- Flush cached netlist ---
    print("=== STEP 0: Forcing netlist cache flush ===")
    E(ws, "asiGenerateNetlist(asiGetCurrentSession())")
    print("  Netlist regenerated.")

    # --- Read current design variables ---
    vars_now = read_vars(ws)
    print(f"\n=== Current ADE design variables ===")
    for k, v in sorted(vars_now.items()):
        print(f"  {k} = {v}")

    # Determine which variable names to use
    vos_var = "vos_var" if "vos_var" in vars_now else None
    tau_var = "tau" if "tau" in vars_now else None

    if vos_var is None:
        print("\nFATAL: 'vos_var' not found in ADE variables. Cannot proceed.")
        return
    if tau_var is None:
        print("\nWARNING: 'tau' not found in ADE variables. Tau check will be skipped.")

    # Candidate node names for both gate paths (try multiple naming conventions)
    vin_candidates  = ["Vin_ILEQ0", "Vin_ILEQ1", "Vin_ILEQ",  "VIN_ILEQ",  "vin_ileq0"]
    vrep_candidates = ["Vrep_ILEQ0","Vrep_ILEQ1","Vrep_ILEQ", "VREP_ILEQ", "vrep_ileq0"]
    extra_nodes     = ["OUT_PAD", "OUT_REP", "D_Out", "DB_Out"]

    # =========================================================
    # PART 1 – vos_var DC tracking test (tau=0)
    # =========================================================
    print(f"\n=== PART 1: vos_var DC coupling check (tau=0) ===")

    if tau_var:
        set_var(ws, tau_var, "0")

    vos_sweep = [-0.20, -0.10, 0.0, 0.10, 0.20]
    rows = []

    for vos in vos_sweep:
        set_var(ws, vos_var, f"{vos:.6f}")
        ready = run_sim(ws, sess)
        if not ready:
            print(f"  vos={vos:+.3f}V -> TIMEOUT waiting for waveform")
            rows.append({"vos_var": vos, "sim_ok": False})
            continue

        row = {"vos_var": vos, "sim_ok": True}

        # Probe all gate-node candidates; take first that returns a value
        vin_val  = None
        vrep_val = None
        vin_node_used  = None
        vrep_node_used = None

        for n in vin_candidates:
            v = probe(ws, n, T_MEAS)
            if v is not None:
                vin_val = v
                vin_node_used = n
                break
        for n in vrep_candidates:
            v = probe(ws, n, T_MEAS)
            if v is not None:
                vrep_val = v
                vrep_node_used = n
                break

        row["Vin_node"]  = vin_node_used
        row["Vrep_node"] = vrep_node_used
        row["Vin_val"]   = vin_val
        row["Vrep_val"]  = vrep_val

        diff_gate = (vrep_val - vin_val) if (vin_val is not None and vrep_val is not None) else None
        row["diff_gate"] = diff_gate

        # Extra nodes
        for n in extra_nodes:
            row[n] = probe(ws, n, T_DOUT if "D_Out" in n or "DB_Out" in n else T_MEAS)

        rows.append(row)

        tag_ok = "[OK]" if diff_gate is not None else "[NOT FOUND - check node names]"
        print(f"  vos={vos:+.3f}V | {vin_node_used}={vin_val} | {vrep_node_used}={vrep_val} | "
              f"diff={diff_gate}  {tag_ok}")

    # Linearity check
    valid = [r for r in rows if r.get("diff_gate") is not None]
    tracking_ok = False
    if len(valid) >= 3:
        expected_deltas = [r["diff_gate"] - valid[0]["diff_gate"] for r in valid]
        vos_deltas      = [r["vos_var"]   - valid[0]["vos_var"]   for r in valid]
        # Simple linearity: diff_gate should change monotonically with vos
        diffs = [r["diff_gate"] for r in valid]
        is_mono = all(diffs[i] <= diffs[i+1]+1e-6 for i in range(len(diffs)-1)) or \
                  all(diffs[i] >= diffs[i+1]-1e-6 for i in range(len(diffs)-1))
        span = max(diffs) - min(diffs) if diffs else 0.0
        tracking_ok = is_mono and span > 1e-4
        print(f"\n  >> Gate differential span across vos sweep: {span*1000:.3f} mV")
        print(f"  >> Monotonic: {is_mono}")
        print(f"  >> COUPLING STATUS: {'PASS — vos_var drives gate differential' if tracking_ok else 'FAIL — nodes not responding'}")
    else:
        span = 0.0
        print("\n  >> FAIL: fewer than 3 valid readings, cannot assess linearity")

    # =========================================================
    # PART 2 – tau sensitivity check (vos=0)
    # =========================================================
    print(f"\n=== PART 2: tau variable sensitivity check (vos=0) ===")
    tau_rows = []

    if tau_var:
        set_var(ws, vos_var, "0")

        for tau_ps in [-20, 0, 20]:
            set_var(ws, tau_var, f"{tau_ps * 1e-12:.6e}")
            ready = run_sim(ws, sess)
            dout_val  = probe(ws, "D_Out",  T_DOUT)
            dbout_val = probe(ws, "DB_Out", T_DOUT)
            diff_val  = (dout_val - dbout_val) if (dout_val is not None and dbout_val is not None) else None
            tau_rows.append({"tau_ps": tau_ps, "D_Out": dout_val, "DB_Out": dbout_val, "diff": diff_val})
            print(f"  tau={tau_ps:+3d}ps | D_Out@1n={dout_val} | DB_Out@1n={dbout_val} | diff={diff_val}")

        tau_diffs = [r["diff"] for r in tau_rows if r["diff"] is not None]
        tau_span  = max(tau_diffs) - min(tau_diffs) if len(tau_diffs) >= 2 else 0.0
        tau_ok    = tau_span > 1e-4
        print(f"\n  >> tau diff-output span: {tau_span*1000:.3f} mV")
        print(f"  >> TAU STATUS: {'PASS — tau shifts latch decision' if tau_ok else 'FAIL — tau has no effect on output'}")
    else:
        tau_ok = False
        print("  tau variable not present, skipping.")

    # =========================================================
    # Summary
    # =========================================================
    print("\n" + "="*55)
    print("HANDSHAKE SUMMARY")
    print("="*55)
    print(f"  vos_var coupling:  {'PASS' if tracking_ok else 'FAIL'}")
    print(f"  tau   coupling:    {'PASS' if tau_ok else 'FAIL'}")

    if tracking_ok and tau_ok:
        print("\n>>> BOTH PASS — ISF pipeline is READY to run.")
        print(">>> Next command:")
        print(">>>   .venv\\Scripts\\python.exe isf_metastable_harvest.py \\")
        print(">>>     --mode full --tau-var tau --vos-var vos_var \\")
        print(">>>     --eval-time 130p --vos-lo -0.2 --vos-hi 0.2")
    elif tracking_ok and not tau_ok:
        print("\n>>> vos_var OK but tau not coupled.")
        print(">>> Check: is there a source expression using 'tau' for step-edge delay?")
    elif not tracking_ok:
        print("\n>>> vos_var still NOT coupled. Gate nodes do not respond to vos_var.")
        print(f">>> Probed Vin nodes:  {vin_candidates}")
        print(f">>> Probed Vrep nodes: {vrep_candidates}")
        print(">>> Are those the correct net names in the schematic?")

    result = {
        "vos_dc_rows": rows,
        "tau_rows": tau_rows,
        "vos_coupling_pass": tracking_ok,
        "tau_coupling_pass": tau_ok,
        "gate_diff_span_V": span,
    }
    out = ROOT / "vos_dc_handshake_result.json"
    out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"\nResult saved -> {out}")


if __name__ == "__main__":
    main()
