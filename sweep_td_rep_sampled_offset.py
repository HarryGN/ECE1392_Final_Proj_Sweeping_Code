from __future__ import annotations

import json
import time
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
from skillbridge import Workspace

ROOT = Path(r'd:/ECE1392/Final_Proj')
OUT_JSON = ROOT / 'td_rep_sampled_offset.json'
OUT_PNG = ROOT / 'td_rep_sampled_offset.png'

CENTER_EDGE_S = 525e-12
WINDOW_HALF_S = 8e-12
NPTS = 161


def E(ws, expr: str):
    try:
        return ws['evalstring'](expr)
    except Exception as ex:
        return {'__error__': str(ex)}


def is_ok(v):
    return v is not None and not isinstance(v, dict) and v != 'nil'


def run_tran(ws, sess):
    E(ws, 'asiGenerateNetlist(asiGetCurrentSession())')
    ws['asiRunSimulation'](sess)
    for _ in range(50):
        probe = E(ws, 'value(v("D_Out" ?result "tran") 1n)')
        if is_ok(probe):
            return True
        time.sleep(0.25)
    return False


def sample_node(ws, node: str, times: np.ndarray) -> np.ndarray:
    vals = []
    for t in times:
        v = E(ws, f'value(v("{node}" ?result "tran") {t:.6e})')
        try:
            vals.append(float(str(v)) if is_ok(v) else np.nan)
        except Exception:
            vals.append(np.nan)
    return np.asarray(vals, dtype=float)


def find_falling_cross_time(times: np.ndarray, ckb: np.ndarray, threshold: float = 0.4) -> float | None:
    for i in range(1, len(times)):
        a = ckb[i - 1]
        b = ckb[i]
        if not np.isfinite(a) or not np.isfinite(b):
            continue
        if a > threshold and b <= threshold:
            t0, t1 = times[i - 1], times[i]
            if b == a:
                return float(t1)
            frac = (threshold - a) / (b - a)
            return float(t0 + frac * (t1 - t0))
    return None


def interp_at(times: np.ndarray, vals: np.ndarray, t_cross: float) -> float | None:
    ok = np.isfinite(vals)
    if np.count_nonzero(ok) < 2:
        return None
    return float(np.interp(t_cross, times[ok], vals[ok]))


def get_design_vars(ws):
    raw = E(ws, 'asiGetDesignVarList(asiGetCurrentSession())')
    out = {}
    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, (list, tuple)) and len(item) >= 2:
                out[str(item[0])] = str(item[1])
    return out


def parse_si(s: str) -> float:
    s = s.strip().lower()
    scale = {'f': 1e-15, 'p': 1e-12, 'n': 1e-9, 'u': 1e-6, 'm': 1e-3, '': 1.0}
    return float(s[:-1]) * scale[s[-1]] if s[-1].isalpha() else float(s)


def main():
    ws = Workspace.open(5055)
    sess = ws['asiGetCurrentSession']()
    vars_now = get_design_vars(ws)

    td0_s = parse_si(vars_now.get('td_rep', '0'))
    sweep = np.arange(td0_s - 1e-12, td0_s + 1.0001e-12, 0.1e-12)
    times = np.linspace(CENTER_EDGE_S - WINDOW_HALF_S, CENTER_EDGE_S + WINDOW_HALF_S, NPTS)

    rows = []
    for td in sweep:
        E(ws, f'asiSetDesignVarVal(asiGetCurrentSession() "td_rep" "{td:.6e}")')
        ok = run_tran(ws, sess)
        if not ok:
            print(f'td_rep={td*1e12:+.2f} ps  TIMEOUT')
            rows.append({'td_rep_s': float(td), 'success': False})
            continue
        ckb = sample_node(ws, 'CKB', times)
        vb = sample_node(ws, 'Vb', times)
        vd = sample_node(ws, 'Vd', times)
        dout = sample_node(ws, 'D_Out', times)
        dbout = sample_node(ws, 'DB_Out', times)
        t_cross = find_falling_cross_time(times, ckb, 0.4)
        if t_cross is None:
            print(f'td_rep={td*1e12:+.2f} ps  NO_CROSS')
            rows.append({'td_rep_s': float(td), 'success': False})
            continue
        vb_s = interp_at(times, vb, t_cross)
        vd_s = interp_at(times, vd, t_cross)
        d_s = interp_at(times, dout, t_cross)
        db_s = interp_at(times, dbout, t_cross)
        diff_s = None if vb_s is None or vd_s is None else vb_s - vd_s
        rows.append({
            'td_rep_s': float(td),
            't_cross_s': float(t_cross),
            'Vb_s': vb_s,
            'Vd_s': vd_s,
            'Vb_minus_Vd_s': diff_s,
            'D_Out_s': d_s,
            'DB_Out_s': db_s,
            'success': diff_s is not None,
        })
        print(f"td_rep={td*1e12:+.2f} ps  sampled(Vb-Vd)={diff_s*1e3:+7.3f} mV  D={d_s:.4f} DB={db_s:.4f}")

    good = [r for r in rows if r.get('success')]
    crossing = None
    for a, b in zip(good, good[1:]):
        va = a['Vb_minus_Vd_s']
        vbv = b['Vb_minus_Vd_s']
        if va == 0 or vbv == 0 or va * vbv < 0:
            crossing = (a, b)
            break

    best = min(good, key=lambda r: abs(r['Vb_minus_Vd_s'])) if good else None

    if good:
        x = np.array([r['td_rep_s'] * 1e12 for r in good])
        y = np.array([r['Vb_minus_Vd_s'] * 1e3 for r in good])
        plt.figure(figsize=(9, 5))
        plt.plot(x, y, 'o-', label='sampled(Vb-Vd) @ cross(CKB,0.4,fall)')
        plt.axhline(0.0, color='k', linestyle='--', linewidth=0.8)
        if best:
            plt.plot(best['td_rep_s'] * 1e12, best['Vb_minus_Vd_s'] * 1e3, 'r*', markersize=16, label='closest to zero')
        plt.xlabel('td_rep [ps]')
        plt.ylabel('Sampled Vb-Vd [mV]')
        plt.title('Targeted td_rep sampled-offset sweep')
        plt.grid(True, alpha=0.3)
        plt.legend()
        plt.tight_layout()
        plt.savefig(OUT_PNG, dpi=160, bbox_inches='tight')
        plt.close()

    summary = {
        'current_td_rep': vars_now.get('td_rep'),
        'nfin_latch_n': vars_now.get('nfin_latch_n'),
        'nfin_latch_p': vars_now.get('nfin_latch_p'),
        'nfin_cross': vars_now.get('nfin_cross'),
        'best_abs_sampled_offset': best,
        'zero_crossing_pair': crossing,
        'rows': rows,
        'plot': str(OUT_PNG),
    }
    OUT_JSON.write_text(json.dumps(summary, indent=2), encoding='utf-8')
    print(f'JSON -> {OUT_JSON}')
    if good:
        print(f'PLOT -> {OUT_PNG}')


if __name__ == '__main__':
    main()
