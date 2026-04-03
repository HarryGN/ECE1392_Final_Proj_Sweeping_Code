from __future__ import annotations

import csv
import json
import time
from pathlib import Path

import numpy as np
from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
OUT_CSV = ROOT / "transient_raw_only.csv"
OUT_JSON = ROOT / "transient_raw_only.json"

T_STOP = 2.0e-9
N_SAMPLES = 401
SIGNALS = [
    "CKB",
    "PRBS1",
    "TX_1_OUT_PAD",
    "TX_0_OUT_PAD",
    "TX_0_OUT_REP",
    "Vb",
    "Vd",
    "D_Out",
    "DB_Out",
]


def E(ws, expr: str):
    try:
        return ws["evalstring"](expr)
    except Exception as ex:
        return {"__error__": str(ex)}


def is_ok(v):
    return v is not None and not isinstance(v, dict) and v != "nil"


def run_tran(ws, sess):
    E(ws, "asiGenerateNetlist(asiGetCurrentSession())")
    ws["asiRunSimulation"](sess)
    for _ in range(50):
        probe = E(ws, 'value(v("D_Out" ?result "tran") 1n)')
        if is_ok(probe):
            return True
        time.sleep(0.25)
    return False


def sample(ws, node: str, times: np.ndarray) -> np.ndarray:
    vals = []
    print(f"Sampling {node} ...", flush=True)
    for t in times:
        v = E(ws, f'value(v("{node}" ?result "tran") {t:.6e})')
        try:
            vals.append(float(str(v)) if is_ok(v) else np.nan)
        except Exception:
            vals.append(np.nan)
    return np.asarray(vals, dtype=float)


def main():
    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()
    print("Running transient ...", flush=True)
    if not run_tran(ws, sess):
        raise RuntimeError("Transient run did not produce readable waveforms")
    print("Transient ready. Exporting samples ...", flush=True)

    times = np.linspace(0.0, T_STOP, N_SAMPLES)
    waves = {name: sample(ws, name, times) for name in SIGNALS}
    waves["Vb_minus_Vd"] = waves["Vb"] - waves["Vd"]

    with OUT_CSV.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([
            "time_s", "time_ns", "CKB", "PRBS1", "TX_1_OUT_PAD", "TX_0_OUT_PAD",
            "TX_0_OUT_REP", "Vb", "Vd", "Vb_minus_Vd", "D_Out", "DB_Out"
        ])
        for i, t in enumerate(times):
            writer.writerow([
                float(t), float(t * 1e9),
                float(waves["CKB"][i]), float(waves["PRBS1"][i]),
                float(waves["TX_1_OUT_PAD"][i]), float(waves["TX_0_OUT_PAD"][i]),
                float(waves["TX_0_OUT_REP"][i]), float(waves["Vb"][i]),
                float(waves["Vd"][i]), float(waves["Vb_minus_Vd"][i]),
                float(waves["D_Out"][i]), float(waves["DB_Out"][i]),
            ])

    summary = {
        "csv": str(OUT_CSV),
        "t_stop_ns": T_STOP * 1e9,
        "samples": N_SAMPLES,
        "signals": SIGNALS + ["Vb_minus_Vd"],
    }
    OUT_JSON.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
