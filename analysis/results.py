"""
SmoothRoute results: turns the CSV files downloaded from the app into the tables and
figures for the review slides and the paper.

    python results.py ../data                    # all trips in the folder
    python results.py ../data --survey ../data/survey/walk.csv

Put one CSV per trip in the folder (marks tapped during the trip are the ground truth).
Outputs go to ./figures (PNG, 200 dpi) and ./tables (CSV).
"""
import argparse
import math
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

MARK_TYPES = ["speed_breaker", "pothole", "rough_patch"]
BLUE, AMBER, GREY, RED = "#1D5DA8", "#E08A00", "#2A3034", "#C62828"
COLORS = {"plain": BLUE, "normalised": AMBER}
LABELS = {"plain": "Plain jolt", "normalised": "Jolt divided by speed"}

plt.rcParams.update({"font.size": 11, "axes.spines.top": False, "axes.spines.right": False,
                     "axes.grid": True, "grid.alpha": 0.25, "figure.dpi": 100})


# ------------------------------------------------------------------ small helpers
def haversine(lat1, lng1, lat2, lng2):
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lng2 - lng1) / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


def wilson(k, n, z=1.96):
    """95% confidence interval for a proportion (used for detection rates)."""
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (c - h, c + h)


def read_meta(path):
    meta = {}
    with open(path, encoding="utf8") as f:
        for line in f:
            if not line.startswith("#"):
                break
            if ":" in line:
                key, value = line[1:].split(":", 1)
                meta[key.strip()] = value.strip()
    return meta


# ------------------------------------------------------------------ loading one trip
def load_trip(path, min_speed):
    meta = read_meta(path)
    raw = pd.read_csv(path, comment="#")
    raw["event"] = raw["event"].fillna("")
    data = raw[(raw["event"] == "") & raw["strength"].notna()].reset_index(drop=True)
    marks = raw[raw["event"].isin(MARK_TYPES)].copy()
    if len(data) < 500:
        return None
    t0 = data["time_ms"].iloc[0]
    data["t"] = (data["time_ms"] - t0) / 1000.0
    marks["t"] = (marks["time_ms"] - t0) / 1000.0
    rate = 1.0 / data["t"].diff().median()
    window = max(5, int(round(rate)))                      # about one second, like the app
    baseline = data["strength"].rolling(window, min_periods=5).median()
    baseline = baseline.fillna(data["strength"])
    data["jolt"] = (data["strength"] - baseline).abs()     # trailing median: only the past, like the app
    speed = data["speed_mps"]
    data["valid"] = (speed >= min_speed).fillna(False)
    data["jolt_norm"] = data["jolt"] / speed.clip(lower=min_speed)
    dt = data["t"].diff().fillna(0).clip(upper=0.5)
    km = float((speed.fillna(0) * dt).sum() / 1000.0)
    return {
        "name": Path(path).stem, "meta": meta, "data": data, "marks": marks.reset_index(drop=True),
        "km": km, "minutes": float(data["t"].iloc[-1] / 60.0), "rate": float(rate),
        "mount": meta.get("mounting", "unknown"), "vehicle": meta.get("vehicle", "") or "unknown",
    }


# ------------------------------------------------------------------ the detector (same steps as the app)
def detect(trip, mode, threshold, min_speed, pause, window=0.3):
    d = trip["data"]
    t = d["t"].to_numpy()
    col = "jolt" if mode == "plain" else "jolt_norm"
    v = np.where(d["valid"].to_numpy(), d[col].to_numpy(), 0.0)
    idx = np.flatnonzero(v > threshold)
    times, peaks, rows = [], [], []
    p = 0
    while p < len(idx):
        k = idx[p]
        end = np.searchsorted(t, t[k] + window, side="right")
        j = k + int(np.argmax(v[k:end]))                   # strongest reading inside the 0.3 s window
        times.append(t[j]); peaks.append(v[j]); rows.append(j)
        p = np.searchsorted(t[idx], t[k] + pause, side="left")   # ignore new bumps during the pause
    return np.array(times), np.array(peaks), rows


def match(det_t, mark_t, pre, post):
    """One detection per marked bump. A detection counts if it is up to `pre` s before the tap or `post` s after."""
    cands = []
    for i, m in enumerate(mark_t):
        lo = np.searchsorted(det_t, m - pre, side="left")
        hi = np.searchsorted(det_t, m + post, side="right")
        for j in range(lo, hi):
            cands.append((abs(det_t[j] - m), i, j))
    cands.sort()
    used_m, used_d, pairs = set(), set(), []
    for _, i, j in cands:
        if i in used_m or j in used_d:
            continue
        used_m.add(i); used_d.add(j); pairs.append((i, j))
    return pairs


# ------------------------------------------------------------------ threshold sweep over all trips
def sweep(trips, mode, thresholds, args):
    rows = []
    for thr in thresholds:
        tp = fn = fp = 0
        km = 0.0
        for trip in trips:
            det_t, _, _ = detect(trip, mode, thr, args.min_speed, args.pause)
            mark_t = trip["marks"]["t"].to_numpy()
            found = len(match(det_t, mark_t, args.pre, args.post))
            tp += found; fn += len(mark_t) - found; fp += len(det_t) - found; km += trip["km"]
        rows.append({"mode": mode, "threshold": thr, "found": tp, "missed": fn, "false_alarms": fp,
                     "recall": tp / (tp + fn) if tp + fn else float("nan"),
                     "precision": tp / (tp + fp) if tp + fp else float("nan"),
                     "false_alarms_per_km": fp / km if km else float("nan")})
    df = pd.DataFrame(rows)
    df["f1"] = 2 * df["precision"] * df["recall"] / (df["precision"] + df["recall"])
    return df


def operating_point(df, budget):
    """Highest detection rate that stays within `budget` false alarms per km."""
    ok = df[df["false_alarms_per_km"] <= budget]
    if ok.empty:
        return df.sort_values("false_alarms_per_km").iloc[0]
    return ok.sort_values(["recall", "precision"], ascending=False).iloc[0]


# ------------------------------------------------------------------ clustering (same rule as the backend)
def cluster_points(points, radius):
    clusters = []
    for lat, lng, trip in points:
        best, best_d = None, 1e18
        for c in clusters:
            dist = haversine(lat, lng, c["lat"], c["lng"])
            if dist <= radius and dist < best_d:
                best, best_d = c, dist
        if best is None:
            clusters.append({"lat": lat, "lng": lng, "n": 1, "trips": {trip}})
        else:
            n = best["n"]
            best["lat"] = (best["lat"] * n + lat) / (n + 1)
            best["lng"] = (best["lng"] * n + lng) / (n + 1)
            best["n"] = n + 1
            best["trips"].add(trip)
    return clusters


# ------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", help="folder with one CSV file per trip")
    ap.add_argument("--survey", help="CSV of a survey walk (marks tapped while standing at each bump)")
    ap.add_argument("--out", default=".", help="where to create the figures and tables folders")
    ap.add_argument("--min-speed", type=float, default=3.0, help="m/s, slower readings are ignored")
    ap.add_argument("--pause", type=float, default=1.0)
    ap.add_argument("--pre", type=float, default=2.0, help="seconds before a tap that still count")
    ap.add_argument("--post", type=float, default=0.5, help="seconds after a tap that still count")
    ap.add_argument("--fa-budget", type=float, default=2.0, help="false alarms per km allowed when choosing thresholds")
    args = ap.parse_args()

    out = Path(args.out)
    figs, tabs = out / "figures", out / "tables"
    figs.mkdir(parents=True, exist_ok=True); tabs.mkdir(parents=True, exist_ok=True)

    trips = [t for t in (load_trip(p, args.min_speed) for p in sorted(Path(args.folder).glob("*.csv"))) if t]
    trips = [t for t in trips if len(t["marks"]) > 0]
    if not trips:
        raise SystemExit("No usable trips: each CSV needs motion readings and at least one marked bump.")

    # ---- table 1: the trips
    summary = pd.DataFrame([{
        "trip": t["name"], "phone": t["meta"].get("phone", ""), "mounting": t["mount"], "vehicle": t["vehicle"],
        "road": t["meta"].get("road", ""), "minutes": round(t["minutes"], 1), "km": round(t["km"], 2),
        "readings": len(t["data"]), "sensor_rate_hz": round(t["rate"]), "marked_bumps": len(t["marks"]),
    } for t in trips])
    summary.to_csv(tabs / "table1_trips.csv", index=False)
    total_marks = int(summary["marked_bumps"].sum())
    print(f"\n{len(trips)} trips, {summary['km'].sum():.1f} km, {total_marks} marked bumps")
    if total_marks < 30:
        print("Note: fewer than 30 marked bumps. Treat the percentages as indicative and record more trips.")

    # ---- table 2 and figure 2: threshold sweeps
    grids = {"plain": np.round(np.arange(0.5, 14.01, 0.25), 2), "normalised": np.round(np.arange(0.05, 3.01, 0.05), 3)}
    sweeps = {m: sweep(trips, m, grids[m], args) for m in grids}
    for m, df in sweeps.items():
        df.to_csv(tabs / f"sweep_{m}.csv", index=False)
    ops = {m: operating_point(sweeps[m], args.fa_budget) for m in sweeps}
    op_rows = []
    for m, r in ops.items():
        lo, hi = wilson(int(r["found"]), int(r["found"] + r["missed"]))
        op_rows.append({"measure": LABELS[m], "threshold": r["threshold"], "marks_found": f"{int(r['found'])}/{int(r['found'] + r['missed'])}",
                        "detection_rate": round(r["recall"], 3), "ci95_low": round(lo, 3), "ci95_high": round(hi, 3),
                        "precision": round(r["precision"], 3), "false_alarms": int(r["false_alarms"]),
                        "false_alarms_per_km": round(r["false_alarms_per_km"], 2)})
    pd.DataFrame(op_rows).to_csv(tabs / "table2_operating_points.csv", index=False)
    print(f"\nAt most {args.fa_budget} false alarms per km:")
    for r in op_rows:
        print(f"  {r['measure']:<24} threshold {r['threshold']:<6} detection rate {r['detection_rate']:.0%} "
              f"(95% CI {r['ci95_low']:.0%} to {r['ci95_high']:.0%}), {r['false_alarms_per_km']} false alarms/km")

    fig, ax = plt.subplots(1, 2, figsize=(11, 4.2))
    for m, df in sweeps.items():
        ax[0].plot(df["false_alarms_per_km"], df["recall"], color=COLORS[m], lw=2, label=LABELS[m])
        ax[1].plot(df["recall"], df["precision"], color=COLORS[m], lw=2, label=LABELS[m])
        r = ops[m]
        ax[0].scatter([r["false_alarms_per_km"]], [r["recall"]], color=COLORS[m], s=70, zorder=3, edgecolor="white")
    ax[0].axvline(args.fa_budget, color=GREY, ls="--", lw=1)
    ax[0].set_xlim(0, max(6.0, args.fa_budget * 3))   # zoom in on the useful range
    ax[0].set_xlabel("False alarms per km"); ax[0].set_ylabel("Detection rate (marked bumps found)")
    ax[0].set_title("Detection rate against false alarms"); ax[0].set_ylim(0, 1.02); ax[0].legend(loc="lower right")
    ax[1].set_xlabel("Detection rate (recall)"); ax[1].set_ylabel("Precision"); ax[1].set_title("Precision against recall")
    ax[1].set_xlim(0, 1.02); ax[1].set_ylim(0, 1.02)
    fig.tight_layout(); fig.savefig(figs / "fig2_detection_tradeoff.png", dpi=200); plt.close(fig)

    # ---- figure 1: one example trip with the detections drawn on it
    trip = max(trips, key=lambda t: len(t["marks"]))
    thr = ops["plain"]["threshold"]
    det_t, det_v, _ = detect(trip, "plain", thr, args.min_speed, args.pause)
    d = trip["data"]
    fig, ax = plt.subplots(2, 1, figsize=(11, 5.4), sharex=True, gridspec_kw={"height_ratios": [3, 1]})
    ax[0].plot(d["t"], d["jolt"], color=GREY, lw=0.6, label="jolt")
    ax[0].axhline(thr, color=RED, ls="--", lw=1.4, label=f"threshold {thr:g} m/s²")
    for i, m in enumerate(trip["marks"]["t"]):
        ax[0].axvline(m, color=BLUE, alpha=0.55, lw=1.4, label="bump you marked" if i == 0 else None)
    ax[0].scatter(det_t, det_v, marker="v", color=AMBER, s=60, zorder=3, edgecolor="black", linewidth=0.5, label="found by the app")
    ax[0].set_ylabel("Jolt (m/s²)"); ax[0].legend(ncol=4, loc="upper right", fontsize=9)
    ax[0].set_title(f"Example trip: {trip['name']} ({trip['vehicle']}, phone {trip['mount']})")
    ax[1].plot(d["t"], d["speed_mps"] * 3.6, color="#2E7D4F")
    ax[1].set_ylabel("km/h"); ax[1].set_xlabel("Time since the start (s)")
    fig.tight_layout(); fig.savefig(figs / "fig1_example_trip.png", dpi=200); plt.close(fig)

    # ---- figure 3: does speed change how big a bump looks?
    peaks = []
    for trip in trips:
        d = trip["data"]
        for _, m in trip["marks"].iterrows():
            w = d[(d["t"] >= m["t"] - args.pre) & (d["t"] <= m["t"] + args.post) & d["valid"]]
            if w.empty:
                continue
            i = w["jolt"].idxmax()
            peaks.append({"trip": trip["name"], "type": m["event"], "speed_kmh": w.loc[i, "speed_mps"] * 3.6,
                          "jolt": w.loc[i, "jolt"], "jolt_norm": w.loc[i, "jolt_norm"]})
    pk = pd.DataFrame(peaks)
    pk.to_csv(tabs / "marked_bump_peaks.csv", index=False)
    if len(pk) >= 4:
        fig, ax = plt.subplots(1, 2, figsize=(11, 4.2))
        r_rows = []
        for a, col, m, lab in [(ax[0], "jolt", "plain", "Peak jolt (m/s²)"), (ax[1], "jolt_norm", "normalised", "Peak jolt per m/s of speed")]:
            a.scatter(pk["speed_kmh"], pk[col], color=COLORS[m], alpha=0.8, edgecolor="white")
            r = float(np.corrcoef(pk["speed_kmh"], pk[col])[0, 1])
            k, b = np.polyfit(pk["speed_kmh"], pk[col], 1)
            xs = np.linspace(pk["speed_kmh"].min(), pk["speed_kmh"].max(), 20)
            a.plot(xs, k * xs + b, color=GREY, lw=1.5)
            a.set_xlabel("Speed when the bump was crossed (km/h)"); a.set_ylabel(lab)
            a.set_title(f"{LABELS[m]}: correlation with speed r = {r:.2f}")
            r_rows.append({"measure": LABELS[m], "pearson_r_with_speed": round(r, 3), "n": len(pk)})
        pd.DataFrame(r_rows).to_csv(tabs / "table3_speed_correlation.csv", index=False)
        fig.tight_layout(); fig.savefig(figs / "fig3_speed_effect.png", dpi=200); plt.close(fig)
        print(f"\nCorrelation of the bump strength with speed: " + ", ".join(f"{r['measure']} r = {r['pearson_r_with_speed']}" for r in r_rows))

    # ---- figure 4: detection rate by speed band, both measures
    bands = [(0, 20), (20, 35), (35, 200)]
    names = ["under 20 km/h", "20 to 35 km/h", "over 35 km/h"]
    rec = {m: [] for m in ops}
    counts = []
    for lo, hi in bands:
        n_all = 0
        for m in ops:
            found = total = 0
            for trip in trips:
                det_t, _, _ = detect(trip, m, ops[m]["threshold"], args.min_speed, args.pause)
                mk = trip["marks"]
                mk = mk[(mk["speed_mps"] * 3.6 >= lo) & (mk["speed_mps"] * 3.6 < hi)]
                found += len(match(det_t, mk["t"].to_numpy(), args.pre, args.post)); total += len(mk)
            rec[m].append(found / total if total else float("nan")); n_all = total
        counts.append(n_all)
    fig, ax = plt.subplots(figsize=(7.5, 4.2))
    x = np.arange(len(bands)); w = 0.36
    for k, m in enumerate(ops):
        ax.bar(x + (k - 0.5) * w, rec[m], w, color=COLORS[m], label=LABELS[m])
    ax.set_xticks(x); ax.set_xticklabels([f"{n}\n(n = {c})" for n, c in zip(names, counts)])
    ax.set_ylim(0, 1.18); ax.set_ylabel("Detection rate"); ax.set_title("Detection rate by speed")
    ax.legend(loc="upper center", ncol=2); fig.tight_layout(); fig.savefig(figs / "fig4_by_speed_band.png", dpi=200); plt.close(fig)

    # ---- figure 5: strength by bump type
    if len(pk):
        kinds = [k for k in MARK_TYPES if (pk["type"] == k).any()]
        fig, ax = plt.subplots(figsize=(7, 4.2))
        ax.boxplot([pk[pk["type"] == k]["jolt"] for k in kinds], showmeans=True)
        ax.set_xticklabels([f"{k.replace('_', ' ')}\n(n = {(pk['type'] == k).sum()})" for k in kinds])
        ax.set_ylabel("Peak jolt (m/s²)"); ax.set_title("How strong each kind of bump feels")
        fig.tight_layout(); fig.savefig(figs / "fig5_by_bump_type.png", dpi=200); plt.close(fig)

    # ---- figure 6: phone mounted or in hand
    mounts = sorted({t["mount"] for t in trips})
    if len(mounts) >= 2:
        thr = ops["plain"]["threshold"]
        rows = []
        for mt in mounts:
            sub = [t for t in trips if t["mount"] == mt]
            tp = fn = fp = 0
            km = sum(t["km"] for t in sub)
            for t in sub:
                det_t, _, _ = detect(t, "plain", thr, args.min_speed, args.pause)
                mk = t["marks"]["t"].to_numpy()
                f = len(match(det_t, mk, args.pre, args.post)); tp += f; fn += len(mk) - f; fp += len(det_t) - f
            rows.append({"phone": mt, "trips": len(sub), "detection_rate": tp / (tp + fn) if tp + fn else float("nan"),
                         "false_alarms_per_km": fp / km if km else float("nan")})
        mdf = pd.DataFrame(rows); mdf.to_csv(tabs / "table4_mounting.csv", index=False)
        fig, ax = plt.subplots(1, 2, figsize=(9, 4))
        ax[0].bar(mdf["phone"], mdf["detection_rate"], color=BLUE); ax[0].set_ylim(0, 1.05); ax[0].set_ylabel("Detection rate")
        ax[1].bar(mdf["phone"], mdf["false_alarms_per_km"], color=AMBER); ax[1].set_ylabel("False alarms per km")
        fig.suptitle(f"Phone placement (plain jolt, threshold {thr:g})"); fig.tight_layout()
        fig.savefig(figs / "fig6_mounting.png", dpi=200); plt.close(fig)
    else:
        print("\nOnly one phone placement in the data, so the mounting figure was skipped.")

    # ---- figure 7: clustering of the detections from all trips
    best_mode = max(ops, key=lambda m: (ops[m]["f1"], m == "normalised"))
    points = []
    for trip in trips:
        _, _, rows = detect(trip, best_mode, ops[best_mode]["threshold"], args.min_speed, args.pause)
        d = trip["data"]
        for j in rows:
            if pd.notna(d["lat"].iloc[j]):
                points.append((float(d["lat"].iloc[j]), float(d["lng"].iloc[j]), trip["name"]))
    if points:
        radii = [5, 10, 15, 20, 30, 50]
        counts_r = [len(cluster_points(points, r)) for r in radii]
        cl = cluster_points(points, 15)
        trips_per = pd.Series([len(c["trips"]) for c in cl]).value_counts().sort_index()
        fig, ax = plt.subplots(1, 2, figsize=(10, 4))
        ax[0].plot(radii, counts_r, marker="o", color=BLUE, lw=2)
        ax[0].axvline(15, color=GREY, ls="--", lw=1)
        ax[0].set_xlabel("Merge radius (m)"); ax[0].set_ylabel("Spots"); ax[0].set_title(f"{len(points)} detections merged into spots")
        ax[1].bar(trips_per.index.astype(str), trips_per.values, color=AMBER)
        ax[1].set_xlabel("Different trips that reported the spot"); ax[1].set_ylabel("Spots"); ax[1].set_title("Confirmation at 15 m")
        fig.tight_layout(); fig.savefig(figs / "fig7_clustering.png", dpi=200); plt.close(fig)
        pd.DataFrame({"radius_m": radii, "spots": counts_r}).to_csv(tabs / "table5_clustering.csv", index=False)
        print(f"\nClustering ({LABELS[best_mode].lower()}): {len(points)} detections became {len(cl)} spots at 15 m; "
              f"{int((trips_per.index >= 2).dot(trips_per.values))} spots were reported by 2 or more trips.")

        # ---- figure 8: position error against a survey walk (optional)
        if args.survey:
            sv = pd.read_csv(args.survey, comment="#")
            sv = sv[sv["event"].isin(MARK_TYPES) & sv["lat"].notna()]
            errs = [min(haversine(r["lat"], r["lng"], c["lat"], c["lng"]) for c in cl) for _, r in sv.iterrows()]
            errs = np.sort(errs)
            fig, ax = plt.subplots(figsize=(6.5, 4))
            ax.step(errs, np.arange(1, len(errs) + 1) / len(errs), where="post", color=BLUE, lw=2)
            ax.set_xlabel("Distance from the surveyed bump to the nearest spot (m)"); ax.set_ylabel("Share of surveyed bumps")
            ax.set_title("Position error of the map spots"); ax.set_ylim(0, 1.02)
            fig.tight_layout(); fig.savefig(figs / "fig8_position_error.png", dpi=200); plt.close(fig)
            print(f"Position error against the survey: median {np.median(errs):.1f} m, "
                  f"90% within {np.percentile(errs, 90):.1f} m, {np.mean(errs <= 15):.0%} within 15 m.")

    print(f"\nFigures: {figs.resolve()}\nTables:  {tabs.resolve()}")


if __name__ == "__main__":
    main()
