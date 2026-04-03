import csv
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(r'd:/ECE1392/Final_Proj')
CSV = ROOT / 'transient_raw_only.csv'
OUT1 = ROOT / 'mid_window_3cycles.png'
OUT2 = ROOT / 'post_fall_10ps.png'

rows = []
with CSV.open(encoding='utf-8') as f:
    r = csv.DictReader(f)
    for row in r:
        rows.append({k: float(v) for k, v in row.items()})

t = np.array([r['time_s'] for r in rows])
ckb = np.array([r['CKB'] for r in rows])
vb = np.array([r['Vb'] for r in rows])
vd = np.array([r['Vd'] for r in rows])
diff = np.array([r['Vb_minus_Vd'] for r in rows])
dout = np.array([r['D_Out'] for r in rows])
dbout = np.array([r['DB_Out'] for r in rows])

# choose falling edge nearest middle of simulation
edges = []
for i in range(1, len(t)):
    if ckb[i-1] > 0.4 and ckb[i] <= 0.4:
        edges.append(i)
mid_idx = len(edges)//2
edge_i = edges[mid_idx]
edge_t = t[edge_i]
period = 35.7e-12

# 3-cycle window around middle edge
w0 = edge_t - 1.2*period
w1 = edge_t + 1.8*period
mask = (t >= w0) & (t <= w1)

fig, axes = plt.subplots(4, 1, figsize=(12, 10), sharex=True)
t_ns = t[mask] * 1e9
axes[0].plot(t_ns, ckb[mask], 'k-', label='CKB')
axes[0].set_ylabel('CKB [V]')
axes[0].legend()
axes[0].grid(True, alpha=0.25)

axes[1].plot(t_ns, vb[mask], 'b-', label='Vb')
axes[1].plot(t_ns, vd[mask], 'r-', label='Vd')
axes[1].set_ylabel('Vb / Vd [V]')
axes[1].legend()
axes[1].grid(True, alpha=0.25)

axes[2].plot(t_ns, diff[mask], 'm-', label='Vb-Vd')
axes[2].axhline(0.0, color='k', linestyle='--', linewidth=0.8)
axes[2].set_ylabel('Vb-Vd [V]')
axes[2].legend()
axes[2].grid(True, alpha=0.25)

axes[3].plot(t_ns, dout[mask], 'g-', label='D_Out')
axes[3].plot(t_ns, dbout[mask], color='orange', label='DB_Out')
axes[3].set_ylabel('Outputs [V]')
axes[3].set_xlabel('Time [ns]')
axes[3].legend()
axes[3].grid(True, alpha=0.25)

fig.suptitle(f'Mid-simulation 3-cycle window around CKB fall @ {edge_t*1e12:.2f} ps')
fig.tight_layout()
fig.savefig(OUT1, dpi=160, bbox_inches='tight')
plt.close(fig)

# 10 ps window immediately after falling edge
z0 = edge_t
z1 = edge_t + 10e-12
mask2 = (t >= z0) & (t <= z1)
fig2, axes2 = plt.subplots(4, 1, figsize=(12, 10), sharex=True)
t2_ps = (t[mask2] - edge_t) * 1e12
axes2[0].plot(t2_ps, ckb[mask2], 'k-')
axes2[0].set_ylabel('CKB [V]')
axes2[0].grid(True, alpha=0.25)

axes2[1].plot(t2_ps, vb[mask2], 'b-', label='Vb')
axes2[1].plot(t2_ps, vd[mask2], 'r-', label='Vd')
axes2[1].set_ylabel('Vb / Vd [V]')
axes2[1].legend()
axes2[1].grid(True, alpha=0.25)

axes2[2].plot(t2_ps, diff[mask2], 'm-')
axes2[2].axhline(0.0, color='k', linestyle='--', linewidth=0.8)
axes2[2].set_ylabel('Vb-Vd [V]')
axes2[2].grid(True, alpha=0.25)

axes2[3].plot(t2_ps, dout[mask2], 'g-', label='D_Out')
axes2[3].plot(t2_ps, dbout[mask2], color='orange', label='DB_Out')
axes2[3].set_ylabel('Outputs [V]')
axes2[3].set_xlabel('Time after CKB fall [ps]')
axes2[3].legend()
axes2[3].grid(True, alpha=0.25)

fig2.suptitle(f'First 10 ps after CKB falling edge @ {edge_t*1e12:.2f} ps')
fig2.tight_layout()
fig2.savefig(OUT2, dpi=180, bbox_inches='tight')
plt.close(fig2)

print(f'edge_t_ps={edge_t*1e12:.3f}')
print(f'OUT1={OUT1}')
print(f'OUT2={OUT2}')
print(f'vb0={vb[edge_i]:.6f} vd0={vd[edge_i]:.6f} diff0_mV={diff[edge_i]*1e3:.3f}')
