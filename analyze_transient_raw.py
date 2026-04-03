import csv
import math
from pathlib import Path

p = Path(r'd:/ECE1392/Final_Proj/transient_raw_only.csv')
rows = []
with p.open(encoding='utf-8') as f:
    reader = csv.DictReader(f)
    for row in reader:
        rows.append({k: float(v) for k, v in row.items()})

for sig in ['D_Out', 'DB_Out', 'Vb_minus_Vd', 'CKB', 'PRBS1', 'TX_0_OUT_REP']:
    vals = [r[sig] for r in rows if not math.isnan(r[sig])]
    print(f'{sig}: min={min(vals):.6f} max={max(vals):.6f} span={max(vals)-min(vals):.6f}')

edges = []
for left, right in zip(rows, rows[1:]):
    if left['CKB'] > 0.4 and right['CKB'] <= 0.4:
        edges.append(right['time_s'])

print(f'edges_found={len(edges)}')
for t in edges[:20]:
    nearest = min(rows, key=lambda r: abs(r['time_s'] - t))
    print(
        f"t={t*1e12:8.2f} ps  "
        f"D_Out={nearest['D_Out']:.6f}  "
        f"DB_Out={nearest['DB_Out']:.6f}  "
        f"Vb-Vd={nearest['Vb_minus_Vd']*1e3:+8.3f} mV  "
        f"PRBS1={nearest['PRBS1']:.6f}  "
        f"TX_0_OUT_REP={nearest['TX_0_OUT_REP']:.6f}"
    )
