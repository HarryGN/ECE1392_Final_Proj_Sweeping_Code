"""
Raw dump v2 — Try multiple SKILL APIs to find what's in the waveform DB.
"""
from __future__ import annotations
from pathlib import Path
from skillbridge import Workspace
import json, numpy as np

ROOT = Path(r"d:/ECE1392/Final_Proj")
OUT  = ROOT / "raw_dump_v2.json"
F28  = 2.8e10


def E(ws, expr):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return f"ERR:{ex}"


def ok(v):
    return v is not None and not (isinstance(v, str) and v.startswith("ERR"))


def sc(v):
    try:
        return complex(str(v).replace(" ", ""))
    except Exception:
        return None


def read_v(ws, node, result, freq_or_time=None):
    if freq_or_time is not None:
        r = E(ws, f'value(v("{node}" ?result "{result}") {freq_or_time:.6e})')
    else:
        r = E(ws, f'v("{node}" ?result "{result}")')
    return r if ok(r) else None


# Nodes to probe
NODES = [
    "D_Out", "DB_Out",
    "OUT_PAD", "OUT_REP",
    "Vin_ILEQ", "Vrep_ILEQ",
    "PORT0:p",
    "VDD", "VSS", "AVDDL",
    "M8:g", "M8<0>:g", "M8<1>:g",
    "M9:g", "M16:g",
    "ctrl_bus",
    "net1", "net2",
]


def main():
    ws   = Workspace.open(5055)
    dump = {}

    # 1. Design vars
    raw_vars = E(ws, "asiGetDesignVarList(asiGetCurrentSession())")
    dvars = {}
    if isinstance(raw_vars, list):
        for p in raw_vars:
            if isinstance(p, (list, tuple)) and len(p) >= 2:
                dvars[str(p[0])] = str(p[1])
    dump["design_variables"] = dvars
    print("\n====== DESIGN VARIABLES ======")
    for k, v in dvars.items():
        print(f"  {k:20s} = {v}")

    # 2. Try to find result names via multiple SKILL calls
    print("\n====== PROBING AVAILABLE RESULTS ======")
    probes = [
        'ocnGetResultNames()',
        'simulator()',
        'results()',
        'asiGetResultList(asiGetCurrentSession())',
        'getData("/D_Out" ?result "ac")',
        'getData("/D_Out" ?result "dc")',
        'getData("/D_Out" ?result "tran")',
        'listSignals()',
        'ocnGetSignals()',
        'ocnYield()',
    ]
    for p in probes:
        r = E(ws, p)
        short = str(r)[:120] if r is not None else "nil"
        print(f"  {p[:50]:50s} → {short}")
        dump[f"probe:{p[:40]}"] = short

    # 3. Force-probe known nodes: DC
    print("\n====== DC (forced probe) ======")
    dc_out = {}
    for node in NODES:
        r = E(ws, f'value(v("{node}" ?result "dc") 0)')
        if ok(r) and r is not None:
            dc_out[node] = str(r)
            print(f"  DC  V({node:25s}) = {r}")
    dump["dc"] = dc_out

    # 4. Force-probe: AC @ 28 GHz
    print("\n====== AC @ 28 GHz (forced probe) ======")
    ac_out = {}
    for node in NODES:
        r = E(ws, f'value(v("{node}" ?result "ac") {F28:.6e})')
        if ok(r) and r is not None:
            c = sc(r)
            if c is not None:
                mag_db = 20*np.log10(abs(c)) if abs(c) > 1e-15 else float("-inf")
                phase  = float(np.degrees(np.angle(c)))
                ac_out[node] = {"raw": str(r), "mag_dB": float(mag_db), "phase_deg": phase}
                print(f"  AC  V({node:25s}) = {abs(c):.4e} V  {mag_db:+8.2f} dB  {phase:+7.1f}°")
            else:
                ac_out[node] = {"raw": str(r)}
                print(f"  AC  V({node:25s}) = {r}")
    dump["ac_28GHz"] = ac_out

    # 5. Force-probe: tran at t=0
    print("\n====== TRAN @ t=0 (forced probe) ======")
    tran_out = {}
    for node in NODES:
        r = E(ws, f'value(v("{node}" ?result "tran") 0)')
        if ok(r) and r is not None:
            tran_out[node] = str(r)
            print(f"  TRAN V({node:25s})@t=0 = {r}")
    dump["tran_t0"] = tran_out

    # 6. Also try SP/PSS results
    print("\n====== OTHER RESULT TYPES ======")
    for res in ["sp", "pss", "pnoise", "xf", "noise"]:
        r = E(ws, f'value(v("D_Out" ?result "{res}") {F28:.6e})')
        if ok(r) and r is not None:
            print(f"  result={res:8s}  D_Out = {r}")
            dump[f"other_{res}_D_Out"] = str(r)

    OUT.write_text(json.dumps(dump, indent=2), encoding="utf-8")
    print(f"\n>>> Full dump → {OUT}")


if __name__ == "__main__":
    main()
