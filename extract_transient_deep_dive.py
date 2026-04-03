from __future__ import annotations

import json
import time
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import csv
from skillbridge import Workspace

ROOT = Path(r"d:/ECE1392/Final_Proj")
OUT_JSON = ROOT / "transient_deep_dive.json"
OUT_FULL = ROOT / "transient_deep_dive_full.png"
OUT_ZOOM = ROOT / "transient_deep_dive_zoom.png"
OUT_CSV = ROOT / "transient_deep_dive_raw.csv"

T_STOP = 2.0e-9
N_SAMPLES = 2401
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


def sample_signal(ws, node: str, times: np.ndarray) -> np.ndarray:
    vals = []
    for t in times:
        v = E(ws, f'value(v("{node}" ?result "tran") {t:.6e})')
        try:
            vals.append(float(str(v)) if is_ok(v) else np.nan)
        except Exception:
            vals.append(np.nan)
    return np.asarray(vals, dtype=float)


def find_transition_window(times: np.ndarray, prbs1: np.ndarray, ckb_period: float) -> tuple[float, float, float]:
    # Use threshold crossing closest to a real transition after initial startup
    threshold = 0.4
    valid = np.isfinite(prbs1)
    prbs = np.where(valid, prbs1, np.nan)
    crossings = []
    for i in range(1, len(prbs)):
        if not np.isfinite(prbs[i - 1]) or not np.isfinite(prbs[i]):
            continue
        a = prbs[i - 1] - threshold
        b = prbs[i] - threshold
        if a == 0:
            crossings.append(times[i - 1])
        elif a * b < 0 and times[i] > 0.2e-9:
            crossings.append(times[i])
    if crossings:
        center = crossings[0]
    else:
        # Fallback to largest slope point
        slope = np.abs(np.diff(np.nan_to_num(prbs, nan=0.0)))
        idx = int(np.argmax(slope)) if len(slope) else len(times) // 2
        center = float(times[idx])
    width = 2.5 * ckb_period
    return center - width / 2, center + width / 2, center


def falling_edges(times: np.ndarray, ckb: np.ndarray, threshold: float = 0.4) -> list[float]:
    edges = []
    for i in range(1, len(ckb)):
        if not np.isfinite(ckb[i - 1]) or not np.isfinite(ckb[i]):
            continue
        if ckb[i - 1] > threshold and ckb[i] <= threshold:
            edges.append(float(times[i]))
    return edges


def nearest_value(times: np.ndarray, values: np.ndarray, t_edge: float) -> float | None:
    if len(times) == 0:
        return None
    idx = int(np.argmin(np.abs(times - t_edge)))
    v = values[idx]
    return None if not np.isfinite(v) else float(v)


def axis_plot(ax, t_ns, traces, title, ylabel):
    for label, arr, style in traces:
        ax.plot(t_ns, arr, style, linewidth=1.3, label=label)
    ax.set_title(title)
    ax.set_ylabel(ylabel)
    ax.grid(True, alpha=0.25)
    if len(traces) > 1:
        ax.legend(loc="upper right", fontsize=8)


def main():
    ws = Workspace.open(5055)
    sess = ws["asiGetCurrentSession"]()

    design_vars_raw = E(ws, "asiGetDesignVarList(asiGetCurrentSession())")
    design_vars = {}
    if isinstance(design_vars_raw, list):
        for item in design_vars_raw:
            if isinstance(item, (list, tuple)) and len(item) >= 2:
                design_vars[str(item[0])] = str(item[1])

    if not run_tran(ws, sess):
        raise RuntimeError("Transient run did not produce readable waveforms")

    times = np.linspace(0.0, T_STOP, N_SAMPLES)
    wave = {name: sample_signal(ws, name, times) for name in SIGNALS}
    wave["Vb_minus_Vd"] = wave["Vb"] - wave["Vd"]

    with OUT_CSV.open("w", newline="", encoding="utf-8") as csvfile:
        writer = csv.writer(csvfile)
        writer.writerow([
            "time_s",
            "time_ns",
            "CKB",
            "PRBS1",
            "TX_1_OUT_PAD",
            "TX_0_OUT_PAD",
            "TX_0_OUT_REP",
            "Vb",
            "Vd",
            "Vb_minus_Vd",
            "D_Out",
            "DB_Out",
        ])
        for idx, t in enumerate(times):
            writer.writerow([
                float(t),
                float(t * 1e9),
                float(wave["CKB"][idx]),
                float(wave["PRBS1"][idx]),
                float(wave["TX_1_OUT_PAD"][idx]),
                float(wave["TX_0_OUT_PAD"][idx]),
                float(wave["TX_0_OUT_REP"][idx]),
                float(wave["Vb"][idx]),
                float(wave["Vd"][idx]),
                float(wave["Vb_minus_Vd"][idx]),
                float(wave["D_Out"][idx]),
                float(wave["DB_Out"][idx]),
            ])

    ckb_period = 35.7e-12
    t0, t1, t_center = find_transition_window(times, wave["PRBS1"], ckb_period)
    mask_zoom = (times >= t0) & (times <= t1)

    edges = falling_edges(times, wave["CKB"])
    sample_report = []
    for t_edge in edges[:12]:
        sample_report.append({
            "t_edge_ps": t_edge * 1e12,
            "Vb_minus_Vd_mV": None if nearest_value(times, wave["Vb_minus_Vd"], t_edge) is None else nearest_value(times, wave["Vb_minus_Vd"], t_edge) * 1e3,
            "D_Out_V": nearest_value(times, wave["D_Out"], t_edge),
            "DB_Out_V": nearest_value(times, wave["DB_Out"], t_edge),
        })

    d_span = float(np.nanmax(wave["D_Out"]) - np.nanmin(wave["D_Out"])) if np.isfinite(wave["D_Out"]).any() else np.nan
    db_span = float(np.nanmax(wave["DB_Out"]) - np.nanmin(wave["DB_Out"])) if np.isfinite(wave["DB_Out"]).any() else np.nan
    dout_stuck = d_span < 0.05 if np.isfinite(d_span) else None
    dbout_stuck = db_span < 0.05 if np.isfinite(db_span) else None

    ileq_active = {
        "nfin_ileq": design_vars.get("nfin_ileq"),
        "V_CTRL0": design_vars.get("V_CTRL0"),
        "V_CTRL1": design_vars.get("V_CTRL1"),
        "active": (design_vars.get("V_CTRL0") not in (None, "0", "0.0") and design_vars.get("V_CTRL1") not in (None, "0", "0.0")),
    }

    full_t_ns = times * 1e9
    zoom_t_ns = times[mask_zoom] * 1e9

    fig, axes = plt.subplots(6, 1, figsize=(15, 16), sharex=True)
    axis_plot(axes[0], full_t_ns, [("CKB", wave["CKB"], "k-")], "Clock Reference", "V")
    axis_plot(axes[1], full_t_ns, [("PRBS1", wave["PRBS1"], "b-"), ("TX_1_OUT_PAD", wave["TX_1_OUT_PAD"], "r-")], "Far-end Source vs Received", "V")
    axis_plot(axes[2], full_t_ns, [("TX_0_OUT_PAD", wave["TX_0_OUT_PAD"], "m-"), ("TX_0_OUT_REP", wave["TX_0_OUT_REP"], "g-")], "Local Echo vs Replica Echo", "V")
    axis_plot(axes[3], full_t_ns, [("Vb", wave["Vb"], "c-"), ("Vd", wave["Vd"], "orange")], "Summing Nodes", "V")
    axis_plot(axes[4], full_t_ns, [("Vb - Vd", wave["Vb_minus_Vd"], "r-")], "Differential Decision Node", "V")
    axis_plot(axes[5], full_t_ns, [("D_Out", wave["D_Out"], "b-"), ("DB_Out", wave["DB_Out"], "g-")], "Output Nodes", "V")
    axes[-1].set_xlabel("Time [ns]")
    plt.tight_layout()
    plt.savefig(OUT_FULL, dpi=150, bbox_inches="tight")
    plt.close(fig)

    fig2, axes2 = plt.subplots(6, 1, figsize=(15, 16), sharex=True)
    axis_plot(axes2[0], zoom_t_ns, [("CKB", wave["CKB"][mask_zoom], "k-")], f"Zoomed Window around PRBS1 transition @ {t_center*1e12:.2f} ps", "V")
    axis_plot(axes2[1], zoom_t_ns, [("PRBS1", wave["PRBS1"][mask_zoom], "b-"), ("TX_1_OUT_PAD", wave["TX_1_OUT_PAD"][mask_zoom], "r-")], "Far-end Source vs Received", "V")
    axis_plot(axes2[2], zoom_t_ns, [("TX_0_OUT_PAD", wave["TX_0_OUT_PAD"][mask_zoom], "m-"), ("TX_0_OUT_REP", wave["TX_0_OUT_REP"][mask_zoom], "g-")], "Local Echo vs Replica Echo", "V")
    axis_plot(axes2[3], zoom_t_ns, [("Vb", wave["Vb"][mask_zoom], "c-"), ("Vd", wave["Vd"][mask_zoom], "orange")], "Summing Nodes", "V")
    axis_plot(axes2[4], zoom_t_ns, [("Vb - Vd", wave["Vb_minus_Vd"][mask_zoom], "r-")], "Differential Decision Node", "V")
    axis_plot(axes2[5], zoom_t_ns, [("D_Out", wave["D_Out"][mask_zoom], "b-"), ("DB_Out", wave["DB_Out"][mask_zoom], "g-")], "Output Nodes", "V")
    axes2[-1].set_xlabel("Time [ns]")
    plt.tight_layout()
    plt.savefig(OUT_ZOOM, dpi=150, bbox_inches="tight")
    plt.close(fig2)

    summary = {
        "design_vars": design_vars,
        "ileq_active": ileq_active,
        "zoom_window_ns": [t0 * 1e9, t1 * 1e9],
        "prbs1_transition_center_ps": t_center * 1e12,
        "d_out_span_v": d_span,
        "db_out_span_v": db_span,
        "d_out_stuck": dout_stuck,
        "db_out_stuck": dbout_stuck,
        "sample_report": sample_report,
        "raw_csv": str(OUT_CSV),
        "full_plot": str(OUT_FULL),
        "zoom_plot": str(OUT_ZOOM),
    }
    OUT_JSON.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print(json.dumps(summary, indent=2))
    print(f"CSV  -> {OUT_CSV}")
    print(f"FULL -> {OUT_FULL}")
    print(f"ZOOM -> {OUT_ZOOM}")
    print(f"JSON -> {OUT_JSON}")


if __name__ == "__main__":
    main()
