import csv
from pathlib import Path

p = Path(r'd:/ECE1392/Final_Proj/transient_raw_only.csv')
rows = []
with p.open(encoding='utf-8') as f:
    reader = csv.DictReader(f)
    for row in reader:
        rows.append({k: float(v) for k, v in row.items()})

# Largest D_Out step between adjacent samples
steps = []
for left, right in zip(rows, rows[1:]):
    dd = right['D_Out'] - left['D_Out']
    steps.append((abs(dd), dd, right['time_s'], right['D_Out'], right['DB_Out'], right['Vb_minus_Vd']))
steps.sort(reverse=True, key=lambda x: x[0])
print('Top 10 |delta D_Out| events:')
for mag, dd, t, d, db, diff in steps[:10]:
    print(f"t={t*1e12:8.2f} ps  dD={dd:+.6f}  D_Out={d:.6f}  DB_Out={db:.6f}  Vb-Vd={diff*1e3:+8.3f} mV")

# CKB falling-edge samples where Vb-Vd is closest to zero
edges = []
for left, right in zip(rows, rows[1:]):
    if left['CKB'] > 0.4 and right['CKB'] <= 0.4:
        edges.append(right)
edges_sorted = sorted(edges, key=lambda r: abs(r['Vb_minus_Vd']))
print('\nCKB falling edges with smallest |Vb-Vd|:')
for r in edges_sorted[:10]:
    print(f"t={r['time_s']*1e12:8.2f} ps  Vb-Vd={r['Vb_minus_Vd']*1e3:+8.3f} mV  D_Out={r['D_Out']:.6f}  DB_Out={r['DB_Out']:.6f}")
