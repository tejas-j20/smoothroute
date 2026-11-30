"""
SYNTHETIC demo trips, only for trying out results.py before you have real data.
Nothing here is measured. NEVER use these numbers or figures in your slides or paper.

    python make_demo_data.py demo_data
    python results.py demo_data --survey demo_data/survey/walk.csv --out demo_out
"""
import sys
from pathlib import Path

import numpy as np

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "demo_data")
(OUT / "survey").mkdir(parents=True, exist_ok=True)
rng = np.random.default_rng(7)
LAT0, LNG0 = 12.9716, 77.5946
M_PER_DEG_LNG = 111195 * np.cos(np.radians(LAT0))
ROUTE_M = 1500
BUMPS = [(120, "speed_breaker"), (260, "pothole"), (390, "speed_breaker"), (520, "rough_patch"), (640, "pothole"),
         (770, "speed_breaker"), (900, "pothole"), (1010, "rough_patch"), (1120, "speed_breaker"), (1230, "pothole"),
         (1330, "rough_patch"), (1420, "speed_breaker")]
KIND = {"speed_breaker": 1.0, "pothole": 0.85, "rough_patch": 0.5}
TRIPS = [  # name, mounting, vehicle, speed m/s, damping factor, hand shakes
    ("trip_01_scooter", "holder", "scooter", 7, 1.0, 0), ("trip_02_scooter_fast", "holder", "scooter", 11, 1.0, 0),
    ("trip_03_car", "holder", "car", 9, 0.6, 0), ("trip_04_car_fast", "holder", "car", 14, 0.6, 0),
    ("trip_05_scooter_hand", "hand", "scooter", 8, 0.5, 7), ("trip_06_scooter_slow", "holder", "scooter", 5, 1.0, 0),
]
HZ = 50

for name, mount, vehicle, base, damp, shakes in TRIPS:
    n_sec = int(ROUTE_M / base * 1.05)
    t = np.arange(0, n_sec, 1 / HZ)
    gps_speed = np.clip(base * (1 + 0.22 * np.sin(np.arange(n_sec + 2) / 9.0) + rng.normal(0, 0.05, n_sec + 2)), 1, None)
    speed = gps_speed[np.minimum(t.astype(int), len(gps_speed) - 1)]
    x = np.cumsum(speed / HZ)                                   # metres travelled
    strength = 9.8 + rng.normal(0, 0.3 * (1.6 if mount == "hand" else 1.0), len(t))
    marks = []
    events = [(d, k, True) for d, k in BUMPS]
    events += [(float(rng.uniform(100, 1400)), "rough_patch", False) for _ in range(2)]   # real bumps nobody marked
    for dist, kind, tapped in events:
        i = int(np.searchsorted(x, dist))
        if i >= len(t) - 60:
            continue
        k = np.arange(0, 25)
        amp = 5.5 * (speed[i] / 6.0) * KIND[kind] * damp
        strength[i:i + 25] += amp * np.exp(-k / 5.0) * np.cos(k * 0.9)
        if tapped:
            tap = i + int(rng.uniform(0.6, 1.4) * HZ)
            marks.append((tap, kind))
    for _ in range(shakes):                                      # a hand adds its own jolts
        i = int(rng.integers(100, len(t) - 100)); strength[i:i + 12] += rng.uniform(3, 6) * np.exp(-np.arange(12) / 4.0)
    start = 1794460000000
    lat = LAT0 + 0 * x
    lng = LNG0 + (x - x[0]) / M_PER_DEG_LNG
    lines = ["# SmoothRoute recording (SYNTHETIC DEMO, not measured data)", "# phone: demo", f"# mounting: {mount}",
             f"# vehicle: {vehicle}", "# road: demo route", f"# started: demo", "# ended: demo", "# detection: not recorded",
             "time_ms,ax,ay,az,strength,gravity_included,lat,lng,gps_accuracy_m,speed_mps,speed_source,event,detect_value"]
    rows = []
    for i in range(len(t)):
        rows.append((start + int(t[i] * 1000), f"0,0,0,{strength[i]:.4f},1,{lat[i]:.7f},{lng[i]:.7f},8.0,{speed[i]:.3f},gps,,"))
    for tap, kind in marks:
        rows.append((start + int(t[tap] * 1000) + 1, f",,,,,{lat[tap]:.7f},{lng[tap]:.7f},8.0,{speed[tap]:.3f},gps,{kind},"))
    rows.sort(key=lambda r: r[0])
    (OUT / f"{name}.csv").write_text("\n".join(lines + [f"{r[0]},{r[1]}" for r in rows]) + "\n")

# a survey walk: marks tapped while standing at each bump (accurate positions)
sv = ["# SmoothRoute recording (SYNTHETIC DEMO survey walk)", "time_ms,ax,ay,az,strength,gravity_included,lat,lng,gps_accuracy_m,speed_mps,speed_source,event,detect_value"]
for n, (dist, kind) in enumerate(BUMPS):
    sv.append(f"{1794470000000 + n * 1000},,,,,,{LAT0:.7f},{LNG0 + dist / M_PER_DEG_LNG:.7f},5.0,0.5,gps,{kind},")
(OUT / "survey" / "walk.csv").write_text("\n".join(sv) + "\n")
print("wrote", len(TRIPS), "demo trips and a survey walk to", OUT)
