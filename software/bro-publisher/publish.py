#!/usr/bin/env python3
"""Render public, uncalibrated BRO observations from Analyzer 1.0 output."""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import json
import os
from pathlib import Path
import tempfile
import zipfile

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image
import pyarrow as pa
import pyarrow.parquet as pq

VERSION = "1.0.0"
UTC = dt.timezone.utc
FREQ = np.arange(49_400_000, 49_700_000, 1000)
MASK = ~np.isin(FREQ, [49_593_000, 49_594_000, 49_595_000])
MEAN = [f"mean_{f}_rel" for f in FREQ]
MAX = [f"max_{f}_rel" for f in FREQ]
BINS = (49.3995, 49.6995)
MAX_EVENTS = 3
DAY_BUDGET = 500 * 1024
EVENT_BUDGET = 250 * 1024

plt.rcParams.update({"font.size": 9, "axes.spines.top": False,
                     "axes.spines.right": False, "axes.axisbelow": True,
                     "figure.facecolor": "white", "axes.facecolor": "white"})


def stamp(s):
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(UTC)


def hours(s, day):
    return (stamp(s) - day).total_seconds() / 3600


def db(a):
    with np.errstate(divide="ignore", invalid="ignore"):
        return 10 * np.log10(a)


def read_csv(z, name):
    return list(csv.DictReader(io.StringIO(z.read(name).decode("utf-8"))))


def matrix(t, cols):
    return np.column_stack([t[c].to_numpy() for c in cols])


def save_png(fig, path, budget):
    """Bound visual size; palette quantisation applies only to the plotted image."""
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=110)
    plt.close(fig)
    buf.seek(0)
    im = Image.open(buf).convert("RGB")
    for colours in (160, 96, 64):
        out = io.BytesIO()
        im.quantize(colors=colours, dither=Image.Dither.NONE).save(
            out, format="PNG", optimize=True)
        if out.tell() <= budget:
            path.write_bytes(out.getvalue())
            return out.tell()
    raise ValueError(f"{path.name}: exceeds PNG budget; review plot instead of hiding data")


def write_json(path, value):
    data = json.dumps(value, indent=2, allow_nan=False) + "\n"
    if path.exists() and path.read_text() == data:
        return
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as f:
        f.write(data)
        tmp = Path(f.name)
    os.replace(tmp, path)


def candidate_groups(rows):
    groups = []
    for r in sorted(rows, key=lambda a: a["start_utc"]):
        if (groups and r["session"] == groups[-1][-1]["session"] and
                (stamp(r["start_utc"]) - stamp(groups[-1][-1]["end_utc"])).total_seconds() <= 60):
            groups[-1].append(r)
        else:
            groups.append([r])
    selected = sorted(groups, key=lambda g: (
        -max(float(a["max_excess_db"]) for a in g), g[0]["start_utc"]))[:MAX_EVENTS]
    return sorted(selected, key=lambda g: g[0]["start_utc"]), len(groups)


def line_segments(ax, x, y, sessions, label, colour, max_gap=0.01, **kw):
    """Break lines at missing intervals and session changes."""
    x, y, sessions = np.asarray(x), np.asarray(y), np.asarray(sessions)
    if not len(x):
        return
    cuts = np.flatnonzero((np.diff(x) > max_gap) | (sessions[1:] != sessions[:-1])) + 1
    for i, inds in enumerate(np.split(np.arange(len(x)), cuts)):
        ax.plot(x[inds], y[inds], color=colour, label=label if i == 0 else None, **kw)


def daily_plot(z, summary, bg, candidates, day, path):
    env, period = read_csv(z, "envelope.csv"), read_csv(z, "periodicity.csv")
    sp = pq.read_table(io.BytesIO(z.read("spectrum_5min.parquet")), columns=[
        "window_start_utc", "session", "fft_count", *MEAN])
    power = matrix(sp, MEAN)
    st = sp["window_start_utc"].to_pylist()
    ss = np.asarray(sp["session"].to_pylist())
    gains = summary["session_statistics"]
    x = np.array([hours(r["start_utc"], day) for r in bg])
    y = np.array([float(r["background_db_rel"]) for r in bg])
    eligible = np.array([r["quality_ok"] == "1" and r["warmup"] == "0" for r in bg])
    sessions = np.array([r["session"] for r in bg])
    fig = plt.figure(figsize=(12, 10.1), layout="constrained")
    gs = fig.add_gridspec(4, 2, height_ratios=[1.15, 1.7, 1, .53])
    ax = fig.add_subplot(gs[0, :])
    ax.scatter(x[eligible], y[eligible], s=2, color="#7796ae", alpha=.55, rasterized=True, label="Acquisition records")
    if (~eligible).any():
        ax.scatter(x[~eligible], y[~eligible], s=3, c="#a7a7a7", label="Excluded")
    for field, lab, c in [("median_db_rel", "15 min median", "#004e77"),
                           ("p20_db_rel", "15 min P20", "#cc7523")]:
        xx, yy, seq = [], [], []
        for r in env:
            if r[field]:
                xx.append(hours(r["window_start_utc"], day) + .125)
                yy.append(float(r[field]))
                seq.append(r["session"])
        line_segments(ax, xx, yy, seq, lab, c, max_gap=.26, lw=1.6)
    for r in candidates:
        ax.axvline(hours(r["start_utc"], day), color="#b65442", lw=.65, alpha=.5)
    ax.set(title="Background power · red ticks: candidate records", ylabel="Relative dB", xlim=(0, 24))
    ax.legend(loc="upper right", ncol=3, fontsize=8)
    ax.grid(alpha=.22)
    ax = fig.add_subplot(gs[1, :])
    image = np.full((300, 288), np.nan)
    # A bin containing more than one session is deliberately blank, not averaged.
    occupied = {}
    for i, t in enumerate(st):
        idx = int((t.astimezone(UTC) - day).total_seconds() // 300)
        if 0 <= idx < 288:
            occupied.setdefault(idx, []).append(i)
    for idx, inds in occupied.items():
        if len(inds) == 1:
            image[:, idx] = db(power[inds[0]])
    # Keep a common scale at the initial gain; shift it when a new
    # instrument configuration moves the distribution outside that range.
    limits = (-85, -77)
    finite = image[np.isfinite(image)]
    if finite.size and not -84 <= np.median(finite) <= -79:
        centre = np.floor(np.median(finite))
        limits = (centre - 2, centre + 6)
    cmap = plt.get_cmap("viridis").copy()
    cmap.set_bad("#e6e8eb")
    im = ax.imshow(image, origin="lower", aspect="auto", interpolation="nearest",
                   extent=(0, 24, *BINS), vmin=limits[0], vmax=limits[1], cmap=cmap)
    cb = fig.colorbar(im, ax=ax, pad=.01, extend="both")
    cb.set_label("Relative dB / bin")
    ax.axhline(49.594, color="white", alpha=.6, lw=.5, ls="--")
    ax.set(title="Dynamic spectrum · 5 min mean · grey: no eligible data",
           ylabel="Frequency (MHz)", xlim=(0, 24))
    ax = fig.add_subplot(gs[2, 0])
    for n, s in enumerate(dict.fromkeys(ss)):
        rows = ss == s
        vals = db(np.average(power[rows], axis=0, weights=sp["fft_count"].to_numpy()[rows]))
        ax.plot(FREQ/1e6, vals, lw=1, label=f"Session {n+1} · {gains[s]['gain_db']:g} dB gain")
    ax.axvspan(49.5925, 49.5955, color="#d19b54", alpha=.3, label="Background mask")
    ax.set(title="FFT-weighted mean spectrum", xlabel="Frequency (MHz)", ylabel="Relative dB")
    ax.legend(fontsize=7)
    ax.grid(alpha=.2)
    ax = fig.add_subplot(gs[2, 1])
    top = [r for r in period if r["rank"] == "1"]
    if top:
        px = [hours(r["window_start_utc"], day)+.5 for r in top]
        py = [float(r["period_s"]) for r in top]
        amplitudes = np.array([float(r["amplitude_pp_db"]) for r in top])
        r2 = [float(r["partial_r2"]) for r in top]
        sc = ax.scatter(px, py, s=12+40*np.minimum(amplitudes,2), c=r2, vmin=0, vmax=1, cmap="Blues", edgecolors="#6584a0", linewidths=.25)
        fig.colorbar(sc, ax=ax, pad=.02, label="Partial R²")
    else:
        ax.text(.5,.5,"No hourly fits", transform=ax.transAxes, ha="center")
    ax.set(title="Strongest hourly exploratory fit", xlabel="UTC hour", ylabel="Period (s)", xlim=(0,24), ylim=(75,605))
    ax.grid(alpha=.2)
    ax = fig.add_subplot(gs[3, :])
    ax.scatter(x[eligible], np.full(eligible.sum(), .65), s=2, c="#27816d")
    ax.scatter(x[~eligible], np.full((~eligible).sum(), .65), s=4, c="#999999")
    ax.set(xlim=(0,24), ylim=(0,1), yticks=[], xlabel="UTC hour", title=(
        f"Data quality · {summary['records']:,} records · {summary['eligible_records']:,} eligible"
        f" · {summary['gaps_between_records']} internal gaps · green: eligible, grey: excluded"))
    ax.set_xticks(range(0,25,2))
    for a in [fig.axes[0], fig.axes[1]]:
        a.set_xticks(range(0,25,2))
        a.set_xlabel("UTC hour")
    fig.suptitle(f"BIENIEWIEC RADIO OBSERVATORY  |  {day.date()} UTC\n"
                 "49.400–49.700 MHz · relative power, uncalibrated · no astronomical classification",
                 x=.02, ha="left", fontsize=13, fontweight="bold")
    return save_png(fig, path, DAY_BUDGET)


def archive_context(archive, summary, bg):
    t = pq.read_table(archive, columns=["start_utc", "end_utc", "session", *MAX])
    meta = t.schema.metadata or {}
    if meta.get(b"bro.schema") != b"bro.spectrum/1":
        raise ValueError("Unsupported archive schema")
    expected = summary["source_sha256"][f"spectrum/BRO_{summary['date_utc']}.csv"]
    if meta.get(b"bro.source_sha256", b"").decode() != expected:
        raise ValueError("Archive and digest source hashes differ")
    starts = t["start_utc"].to_pylist()
    sessions = np.array(t["session"].to_pylist())
    if (len(starts) != len(bg) or any(t != stamp(r["start_utc"]) for t,r in zip(starts,bg))
            or any(s != r["session"] for s,r in zip(sessions,bg))):
        raise ValueError("Archive and digest rows differ")
    return t, starts, sessions, matrix(t, MAX)


def event_plot(group, context, bg, day, path):
    t, starts, sessions, values = context
    session = group[0]["session"]
    start, end = stamp(group[0]["start_utc"]), stamp(group[-1]["end_utc"])
    eligible = np.array([r["quality_ok"] == "1" and r["warmup"] == "0" for r in bg])
    ref = np.median(values[(sessions == session) & eligible], axis=0)
    chosen = np.array([start-dt.timedelta(minutes=5) <= x <= end+dt.timedelta(minutes=5)
                       for x in starts]) & (sessions == session)
    indices = np.flatnonzero(chosen)
    matrix_db = db(values[indices] / ref)
    matrix_db[:, ~MASK] = np.nan
    offsets = [(starts[i]-start).total_seconds()/60 for i in indices]
    ends = t["end_utc"].to_pylist()
    fig, (ax, ax2) = plt.subplots(2, 1, figsize=(10.6, 6.0), height_ratios=[2,1], layout="constrained")
    cmap = plt.get_cmap("magma").copy()
    cmap.set_bad("#e6e8eb")
    # Render each contiguous run separately, keeping time gaps blank.
    cuts = [j for j in range(1,len(indices)) if starts[indices[j]] != ends[indices[j-1]]]
    for run in np.split(np.arange(len(indices)), cuts):
        edges = [offsets[j] for j in run] + [(ends[indices[run[-1]]]-start).total_seconds()/60]
        im = ax.pcolormesh(edges, np.linspace(*BINS,301), matrix_db[run].T,
                           vmin=0,vmax=24,cmap=cmap,shading="flat")
    fig.colorbar(im, ax=ax, label="Max excess (dB)", extend="both")
    ax.axvspan(0,(end-start).total_seconds()/60,facecolor="none",edgecolor="#72cef6",lw=1,ls="--")
    ax.set(title="Interval max-hold relative to same-day/session median max",
           ylabel="Frequency (MHz)", xlabel="Minutes from first candidate")
    top = max(group,key=lambda r:float(r["max_excess_db"]))
    at = starts.index(stamp(top["start_utc"]))
    peak = db(values[at]/ref)
    peak[~MASK] = np.nan
    ax2.plot(FREQ/1e6, peak, color="#174b70", lw=1)
    ax2.axhline(6,color="#b86a29",ls="--",lw=1)
    ax2.set(title="Strongest candidate record · 6 dB threshold",
            xlabel="Frequency (MHz)", ylabel="Max excess (dB)")
    ax2.grid(alpha=.2)
    fig.suptitle(f"{start:%Y-%m-%d %H:%M:%S} UTC  |  UNCLASSIFIED CANDIDATE\n"
                 f"{int(top['bins_gt6db'])} bins above threshold · +{float(top['max_excess_db']):.1f} dB peak · maxima may not be simultaneous",
                 x=.02,ha="left",fontsize=12)
    return save_png(fig,path,EVENT_BUDGET)


def publish(digest, site, archive=None, allow_partial=False):
    pa.set_cpu_count(1)
    pa.set_io_thread_count(1)
    with zipfile.ZipFile(digest) as z:
        summary = json.loads(z.read("summary.json"))
        if summary["digest_schema"] != "bro.digest/1" or summary["mask_hz"] != FREQ[~MASK].tolist():
            raise ValueError("Unsupported digest schema or frequency mask")
        day = stamp(summary["date_utc"] + "T00:00:00Z")
        if day.date() >= dt.datetime.now(UTC).date() and not allow_partial:
            raise ValueError("Only completed UTC dates are published by default")
        # A past day may have genuine acquisition gaps; report them, do not hide them.
        final = site / "observations" / str(day.date())
        final.parent.mkdir(parents=True, exist_ok=True)
        old = json.loads((final / "summary.json").read_text()) if (final / "summary.json").exists() else None
        if old and stamp(old["end_utc"]) > stamp(summary["source_end_utc"]):
            raise ValueError("Refusing to replace a longer observation with a shorter snapshot")
        bg, candidates = read_csv(z,"background.csv"), read_csv(z,"anomalies.csv")
        if len(bg) != summary["records"] or len(candidates) != summary["candidate_records"]:
            raise ValueError("Digest record counts differ")
        groups, n_groups = candidate_groups([r for r in candidates if r["warmup"] == "0"])
        context = archive_context(archive,summary,bg) if archive else None
        with tempfile.TemporaryDirectory(dir=final.parent, prefix=".render-") as tmp:
            stage = Path(tmp)
            daily_size = daily_plot(z,summary,bg,candidates,day,stage/"daily.png")
            public_events = []
            if context:
                for group in groups:
                    at = stamp(group[0]["start_utc"])
                    name = f"event-{at:%H%M%S}.png"
                    size = event_plot(group,context,bg,day,stage/name)
                    strongest = max(group,key=lambda r:float(r["max_excess_db"]))
                    public_events.append({"start_utc":group[0]["start_utc"],
                        "end_utc":group[-1]["end_utc"],"records":len(group),
                        "peak_excess_db":round(float(strongest["max_excess_db"]),2),
                        "bins_gt6db":int(strongest["bins_gt6db"]),"image":name,"bytes":size})
            # Explicit allowlist: never copy telemetry, event log, session IDs, or host metadata.
            out = {"date":str(day.date()),"publisher_version":VERSION,
                   "analyzer_version":summary["analyzer_version"],"input_id":summary["input_id"],
                   "start_utc":summary["source_start_utc"],"end_utc":summary["source_end_utc"],
                   "observed_seconds":round(summary["observed_seconds_in_utc_day"],2),
                   "records":summary["records"],"eligible_records":summary["eligible_records"],
                   "gaps":summary["gaps_between_records"],"dropped_blocks":summary["application_dropped_blocks"],
                   "adc_rails":summary["adc_rail_count"],"candidate_records":summary["candidate_records"],
                   "candidate_groups_post_warmup":n_groups,"gain_db":sorted({v["gain_db"] for v in summary["session_statistics"].values()}),
                   "daily_bytes":daily_size,"events":public_events,
                   "source_utc_day_complete":bool(summary["missing_seconds_in_utc_day"] < 15)}
            write_json(stage/"summary.json",out)
            final.mkdir(exist_ok=True)
            for path in stage.iterdir():
                os.replace(path, final/path.name)
            for path in final.glob("event-*.png"):
                if path.name not in {e["image"] for e in public_events}:
                    path.unlink()
    # Do not publish arbitrary contents of directories; only our versioned summaries.
    index = []
    for p in (site/"observations").glob("????-??-??/summary.json"):
        item = json.loads(p.read_text())
        if item.get("publisher_version") == VERSION and item.get("date") == p.parent.name:
            index.append({k:item[k] for k in ("date","start_utc","end_utc","observed_seconds",
                                              "records","candidate_records","source_utc_day_complete")})
    write_json(site/"index.json",sorted(index,key=lambda v:v["date"],reverse=True))
    print(f"{day.date()}: daily PNG {daily_size/1024:.1f} KiB; {len(public_events)}/{n_groups} candidate group plots")
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--digest",type=Path,required=True)
    p.add_argument("--archive",type=Path)
    p.add_argument("--site",type=Path,required=True)
    p.add_argument("--allow-partial",action="store_true",help="Local preview of active UTC date")
    a = p.parse_args()
    publish(a.digest,a.site,a.archive,a.allow_partial)


if __name__ == "__main__":
    main()
