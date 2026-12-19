#!/usr/bin/env python3
"""Build a versioned multi-day relative-power profile from selected daily digests."""
import argparse
import csv
import datetime as dt
import io
import json
from pathlib import Path
import tempfile
import zipfile

import numpy as np
import pyarrow as pa

from analyze import UTC, parsed_time, sha, write_json, write_parquet
from astronomy import METHOD
from diagnostics import STATE_METHOD

VERSION = "bro.profile/1"
BINS_PER_DAY = 96  # 15-minute bins
SCHEMA = pa.schema([
    ("bin_index", pa.int16()), ("bin_start_hours", pa.float64()),
    ("config_id", pa.string()), ("config_known", pa.bool_()),
    ("noise_state", pa.string()), ("solar_class", pa.string()),
    ("periodic_hour_flag", pa.string()), ("records", pa.int64()),
    ("independent_utc_days", pa.int32()), ("observed_seconds", pa.float64()),
    ("p10_db_rel", pa.float64()), ("median_db_rel", pa.float64()),
    ("p90_db_rel", pa.float64()), ("median_of_day_medians_db_rel", pa.float64()),
    ("day_median_iqr_db", pa.float64()),
])


def load_digest(path):
    raw = path.read_bytes()
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        summary = json.loads(z.read("summary.json"))
        if (summary.get("astronomy", {}).get("method") != METHOD or
                summary.get("noise_state_method") != STATE_METHOD):
            raise ValueError(f"Unsupported profile input: {path}")
        rows = list(csv.DictReader(io.StringIO(z.read("background.csv").decode())))
    if len(rows) != summary["records"]:
        raise ValueError(f"Record count mismatch: {path}")
    return summary, rows, sha(raw)


def selected_paths(root):
    """Choose one longest past-day 1.1 revision; refuse ambiguous ties."""
    today = dt.datetime.now(UTC).date()
    selected = []
    for daydir in sorted(root.glob("????-??-??")):
        day = dt.date.fromisoformat(daydir.name)
        if day >= today:
            continue
        options = []
        for revision in daydir.iterdir():
            path = revision / f"BRO_{day}_digest.zip"
            info = revision / "digest" / "summary.json"
            if not (path.is_file() and info.is_file()):
                continue
            summary = json.loads(info.read_text())
            if summary.get("astronomy", {}).get("method") != METHOD:
                continue
            options.append((summary["observed_seconds_in_utc_day"], path))
        if options:
            best = max(item[0] for item in options)
            ties = [p for seconds,p in options if seconds == best]
            if len(ties) != 1:
                raise ValueError(f"Ambiguous revisions for {day}; specify --digest explicitly")
            selected.append(ties[0])
    return selected


def make_profile(paths, output):
    if not paths:
        raise ValueError("No compatible daily digest revisions")
    buckets = {"lst": {}, "utc": {}}
    inputs = []
    days = set()
    context = None
    for path in paths:
        summary, rows, digest_hash = load_digest(path)
        day = summary["date_utc"]
        if day in days:
            raise ValueError("Duplicate UTC date; choose one revision")
        if dt.date.fromisoformat(day) >= dt.datetime.now(UTC).date():
            raise ValueError("Active or future dates are excluded from multi-day profiles")
        days.add(day)
        a = summary["astronomy"]
        this = [a[k] for k in ("method", "latitude_deg", "longitude_deg",
                               "altitude_m", "astropy_version", "erfa_version", "iers_data_version")]
        if context is not None and this != context:
            raise ValueError("Astronomical context/version differs; reprocess consistently")
        context = this
        inputs.append({"date": day, "input_id": summary["input_id"], "digest_sha256": digest_hash})
        for row in rows:
            if row["eligible"] != "1":
                continue
            start, end = parsed_time(row["start_utc"]), parsed_time(row["end_utc"])
            if str(start.date()) != day or end <= start:
                raise ValueError("Invalid daily interval")
            mid = start + (end-start)/2
            # Clip duration at UTC midnight, consistent with daily coverage.
            midnight = dt.datetime.combine(start.date()+dt.timedelta(days=1), dt.time(), UTC)
            seconds = (min(end,midnight)-start).total_seconds()
            power = float(row["background_db_rel"])
            alt = float(row["sun_altitude_deg"])
            lst = float(row["lst_hours"]) % 24
            utc = (mid.hour + mid.minute/60 + (mid.second+mid.microsecond/1e6)/3600)
            if not np.all(np.isfinite([power,alt,lst,utc])):
                raise ValueError("Invalid eligible profile record")
            solar = "dark" if alt < -18 else ("below_horizon" if alt < 0 else "above_horizon")
            # Unknown labels cannot safely merge different receiver sessions.
            config_id = row["config_id"]
            if row["config_known"] != "1" and not config_id.startswith("legacy-"):
                config_id += ":" + row["session"]
            for axis, hour in (("lst",lst),("utc",utc)):
                key = (min(BINS_PER_DAY-1,int(hour*4)),config_id,row["config_known"]=="1",
                       row["noise_state"],solar,row["periodic_hour_flag"])
                groups = buckets[axis].setdefault(key,{})
                groups.setdefault(day,[]).append((power,seconds))
    inputs.sort(key=lambda i:i["date"])
    identity = sha(json.dumps([VERSION, context, inputs], sort_keys=True).encode())
    target = output / identity[:20]
    output.mkdir(parents=True, exist_ok=True)
    if target.exists():
        manifest = json.loads((target/"manifest.json").read_text())
        if manifest["profile_id"] != identity or any(sha((target/name).read_bytes()) != digest
                   for name,digest in manifest["output_sha256"].items()):
            raise ValueError("Existing profile failed integrity check")
        return target
    with tempfile.TemporaryDirectory(dir=output) as temp:
        stage = Path(temp)/"profile"
        stage.mkdir()
        for axis, groups in buckets.items():
            output_rows = []
            for key, by_day in sorted(groups.items()):
                powers = np.concatenate([np.asarray(v)[:,0] for v in by_day.values()])
                p10, median, p90 = np.percentile(powers,[10,50,90])
                medians = np.array([np.median(np.asarray(v)[:,0]) for v in by_day.values()])
                iqr = (float(np.diff(np.percentile(medians,[25,75]))[0])
                       if len(medians)>1 else None)
                seconds = sum(sum(s for _,s in v) for v in by_day.values())
                ix,*fields = key
                output_rows.append(dict(zip(SCHEMA.names,[ix,ix/4,*fields,len(powers),len(by_day),
                             seconds,p10,median,p90,np.median(medians),iqr])))
            table = pa.Table.from_pylist(output_rows,schema=SCHEMA).replace_schema_metadata(
                {b"bro.schema":VERSION.encode(),b"bro.axis":axis.encode(),
                 b"bro.profile_id":identity.encode(),b"bro.units":b"relative uncalibrated dB"})
            write_parquet(table, stage/f"{axis}_profile.parquet", verify=True)
        write_json(stage/"manifest.json",{"profile_id":identity,"profile_schema":VERSION,
            "inputs":inputs,"astronomy_context":context,
            "output_sha256":{p.name:sha(p.read_bytes()) for p in stage.iterdir()},
            "notes":["15-minute bins; UTC day counts are not proof of statistical independence.",
                     "Quantiles pool original 10.24 s records, not daily percentiles.",
                     "Day-median IQR describes observed between-day variability, not a confidence interval.",
                     "Legacy unknown configurations are split by session; no uncalibrated gain stitching.",
                     "Solar classes and noise/tone flags are exploratory; not astronomical classification."]})
        stage.rename(target)
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--analysis-dir", type=Path, default=Path.home()/"BRO/analysis")
    parser.add_argument("--digest", type=Path,nargs="+",help="Explicit one revision per UTC date")
    parser.add_argument("--output-dir", type=Path,default=Path.home()/"BRO/profiles")
    args = parser.parse_args()
    pa.set_cpu_count(1)
    pa.set_io_thread_count(1)
    print(make_profile(args.digest or selected_paths(args.analysis_dir),args.output_dir))


if __name__ == "__main__":
    main()
