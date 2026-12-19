#!/usr/bin/env python3
"""BRO Analyzer: read-only daily archive and reproducible analysis digest."""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import zipfile

import numpy as np
import pyarrow as pa
import pyarrow.csv as acsv
import pyarrow.parquet as pq

from astronomy import astronomy, context_metadata, LATITUDE, LONGITUDE
from diagnostics import noise_states, narrowband, STATE_METHOD, NARROW_METHOD

VERSION = "1.1.0"
ARCHIVE_SCHEMA = "bro.spectrum/1"
DIGEST_SCHEMA = "bro.digest/1"
UTC = dt.timezone.utc
US = 1_000_000
FREQ = np.arange(49_400_000, 49_700_000, 1000)
MASK_HZ = [49_593_000, 49_594_000, 49_595_000]
MASK = ~np.isin(FREQ, MASK_HZ)
CADENCE = 10.24
WARM_UP_S = 2400
META = ["start_utc", "end_utc", "session", "elapsed_s", "fft_count",
        "iq_samples", "adc_rail_count", "coverage_ratio", "dropped_blocks",
        "dropped_blocks_total", "queue_depth"]
STATS = ("mean", "std", "max")
BINS = {s: [f"{s}_{f}_rel" for f in FREQ] for s in STATS}
HEADER = META + sum((BINS[s] for s in STATS), [])
TS = pa.timestamp("us", tz="UTC")
TYPES = {n: pa.int64() for n in META[4:] if n != "coverage_ratio"}
TYPES.update(start_utc=TS, end_utc=TS, session=pa.string(),
             elapsed_s=pa.float64(), coverage_ratio=pa.float64())
TYPES.update({n: pa.float64() for n in HEADER[11:]})
TELEMETRY_HEADER = ["utc", "session", "thermal_zones_c", "load_1m", "ntp_sync"]
EVENT_HEADER = ["utc", "event", "details"]
ADC_HEADER = ["start_utc", "end_utc", "session", "config_id", "mode", "iq_samples",
              "i_dc_codes", "q_dc_codes", "i_rms_codes", "q_rms_codes",
              "i_std_codes", "q_std_codes", "i_peak_codes", "q_peak_codes"]


def session_config(meta):
    if meta["version"] == "1.2.0":
        cfg = meta["config"]
        config_id = sha(json.dumps(cfg, sort_keys=True, separators=(",", ":")).encode())
        if (meta["config_id"] != config_id or cfg["gain_db"] != meta["gain_db"]
                or cfg["tuner_center_hz"] != meta["center_hz"]
                or cfg["sample_rate"] != meta["sample_rate"]
                or cfg["frequencies_hz"] != meta["frequencies_hz"]
                or cfg["fft"] != meta["fft"]
                or cfg["acquisition_version"] != meta["version"]
                or meta["mode"] not in ("observation", "gain_test", "hardware_test")
                or meta["adc_schema"] != "bro.adc/1"):
            raise ValueError("Invalid 1.2 session configuration")
        return config_id, meta["mode"], cfg["hardware_config"] != "unspecified"
    # Historical setup changes cannot be reconstructed from 1.1 session JSON.
    # Do not silently combine distinct legacy sessions.
    return "legacy-" + meta["session"], "observation", False


def adc_matches(raw, starts, ends, sessions, samples, config, modes, partial):
    """Align optional sidecar rows by exact interval/session. Missing diagnostics stay missing."""
    matched = np.zeros(len(starts), bool)
    if raw is None:
        return matched
    lookup = {(int(t), s): i for i,(t,s) in enumerate(zip(starts,sessions))}
    for row in csv_rows(raw, ADC_HEADER):
        start = round(parsed_time(row[0]).timestamp()*US)
        end = round(parsed_time(row[1]).timestamp()*US)
        i = lookup.get((start,row[2]))
        if i is None and partial and start > starts[-1]:
            continue  # active sidecar may grow after the spectrum snapshot
        if i is None or matched[i] or (end, row[3], row[4], int(row[5])) != (
                ends[i], config[i], modes[i], samples[i]):
            raise ValueError("Unmatched, duplicate or inconsistent ADC diagnostics")
        vals = np.array(row[6:], dtype=float)
        if not (np.all(np.isfinite(vals)) and np.all(np.abs(vals) <= 127.50001)
                and np.all(vals[2:] >= 0)):
            raise ValueError("Invalid ADC diagnostics")
        matched[i] = True
    return matched


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read_prefix(path, partial=False):
    """Bound a read to the size observed at open. Never alter source files."""
    with path.open("rb") as f:
        size = os.fstat(f.fileno()).st_size
        data = f.read(size)
    if len(data) != size:
        raise ValueError(f"Source changed during read: {path}")
    if data and not data.endswith(b"\n"):
        if not partial:
            raise ValueError(f"Unterminated last record: {path}")
        data = data[:data.rfind(b"\n") + 1]
    return data


def write_json(path, obj):
    path.write_text(json.dumps(obj, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def csv_rows(data, header):
    reader = csv.reader(io.StringIO(data.decode("utf-8"), newline=""), strict=True)
    if next(reader, None) != header:
        raise ValueError(f"Unexpected CSV schema (expected {header})")
    result = list(reader)
    if any(len(row) != len(header) for row in result):
        raise ValueError("Malformed auxiliary CSV record")
    return result


def write_csv(path, header, rows):
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        writer.writerows(rows)


def parse_spectrum(data):
    header = next(csv.reader(io.StringIO(data.split(b"\n", 1)[0].decode("utf-8"))))
    if header != HEADER:
        raise ValueError("Unsupported spectrum schema; expected BRO Radiometer 1.1")
    table = acsv.read_csv(
        pa.BufferReader(data),
        read_options=acsv.ReadOptions(use_threads=False, block_size=2**20),
        convert_options=acsv.ConvertOptions(column_types=TYPES,
                                             timestamp_parsers=[acsv.ISO8601]),
    )
    if table.num_rows == 0 or any(c.null_count for c in table.columns):
        raise ValueError("Spectrum contains no rows or nulls")
    return table.replace_schema_metadata({
        b"bro.schema": ARCHIVE_SCHEMA.encode(),
        b"bro.analyzer_version": VERSION.encode(),
        b"bro.units": b"relative linear power per FFT bin; std population",
        b"bro.source_sha256": sha(data).encode(),
        b"bro.time": b"UTC microseconds; daily membership by start_utc",
    })


def col(table, name):
    return table[name].combine_chunks().to_numpy(zero_copy_only=False)


def utc_us(table, name):
    return table[name].cast(pa.int64()).combine_chunks().to_numpy()


def timestamp(value):
    return dt.datetime.fromtimestamp(int(value) / US, UTC).isoformat(timespec="microseconds")


def parsed_time(value):
    t = dt.datetime.fromisoformat(value)
    if t.utcoffset() is None:
        raise ValueError(f"Timestamp lacks timezone: {value}")
    return t.astimezone(UTC)


def write_parquet(table, path, verify=False):
    floats = [f.name for f in table.schema if pa.types.is_floating(f.type)]
    dictionaries = [f.name for f in table.schema if pa.types.is_string(f.type)]
    pq.write_table(table, path, version="2.6", compression="zstd",
                   compression_level=3, use_dictionary=dictionaries,
                   use_byte_stream_split=floats, row_group_size=1024)
    if verify:
        restored = pq.read_table(path, use_threads=False)
        if not restored.equals(table, check_metadata=True):
            raise RuntimeError(f"Parquet round-trip failed: {path}")


def groups(t, sessions, seconds):
    """Group by absolute UTC window AND session, including disjoint sessions."""
    buckets = t // (seconds * US) * (seconds * US)
    result = {}
    for i, key in enumerate(zip(buckets.tolist(), sessions)):
        result.setdefault(key, []).append(i)
    for (bucket, session), indices in sorted(result.items()):
        yield bucket, session, np.asarray(indices, dtype=np.int64)


def db(x):
    return 10 * np.log10(x)


def grouped_spectrum(means, stds, maxima, weights):
    """Pooled per-FFT population moments, in linear power."""
    mu = np.average(means, axis=0, weights=weights)
    variance = np.average(stds**2 + (means - mu)**2, axis=0, weights=weights)
    return mu, np.sqrt(np.maximum(variance, 0)), np.max(maxima, axis=0)


def periodicity(times, sessions, background, eligible):
    """Exploratory hourly sinusoidal fits; no significance or source classification."""
    for bucket, session, indices in groups(times, sessions, 3600):
        i = indices[eligible[indices]]
        if len(i) < 280 or (times[i[-1]] - times[i[0]]) / US < 2700:
            continue
        t = (times[i] - times[i[0]]) / US
        y = background[i]
        base = np.column_stack([np.ones(len(t)), (t - t.mean()) / 3600])
        base_res = y - base @ np.linalg.lstsq(base, y, rcond=None)[0]
        ss = np.dot(base_res, base_res)
        if ss <= 0:
            continue
        fs = np.arange(1/600, 1/80 + 1/(8*3600), 1/(8*3600))
        peaks = []
        for f in fs:
            phase = 2*np.pi*f*t
            x = np.column_stack([base, np.sin(phase), np.cos(phase)])
            coeff = np.linalg.lstsq(x, y, rcond=None)[0]
            res = y - x @ coeff
            peaks.append((1 - np.dot(res, res)/ss, f, 2*np.hypot(*coeff[2:])))
        selected = []
        for r2, f, amplitude in sorted(peaks, reverse=True):
            if all(abs(f - previous) >= 1/t[-1] for previous in selected):
                selected.append(f)
                yield [timestamp(bucket), session, len(selected), len(i),
                       1/f, amplitude, r2]
                if len(selected) == 3:
                    break


def allan(times, sessions, background, eligible, starts):
    """Overlapping Allan deviation of dB series; never cross gaps or sessions."""
    valid = np.flatnonzero(eligible)
    breaks = np.flatnonzero((np.diff(valid) != 1) |
                             (sessions[valid[1:]] != sessions[valid[:-1]]) |
                             (starts[valid[1:]] != times[valid[:-1]]) |
                             (np.abs(np.diff(times[valid])/US - CADENCE) > .25)) + 1
    runs = [background[i] for i in np.split(valid, breaks) if len(i) > 1]
    for m in (1, 2, 6, 12, 30, 60, 120, 352):
        total, pairs = 0., 0
        for run in runs:
            if len(run) < 2*m:
                continue
            c = np.r_[0., np.cumsum(run)]
            averages = (c[m:] - c[:-m])/m
            delta = averages[m:] - averages[:-m]
            total += float(np.dot(delta, delta))
            pairs += len(delta)
        if pairs:
            yield [m*CADENCE, pairs, np.sqrt(total/(2*pairs))]


def collect_inputs(root, day, partial):
    filename = f"BRO_{day}.csv"
    data = read_prefix(root / "spectrum" / filename, partial)
    table = parse_spectrum(data)
    sessions = {}
    for session in sorted(set(table["session"].to_pylist())):
        if len(session) != 32 or any(c not in "0123456789abcdef" for c in session):
            raise ValueError("Invalid acquisition session identifier")
        file = root / "sessions" / f"{session}.json"
        raw = file.read_bytes()
        meta = json.loads(raw)
        if (meta["session"] != session or meta["frequencies_hz"] != FREQ.tolist()
                or meta["fft"] != 2048 or meta["sample_rate"] != 2_048_000
                or meta["center_hz"] != 49_850_000
                or meta["units"] != "relative linear power per FFT bin"
                or meta["version"] not in ("1.1.0", "1.2.0")):
            raise ValueError(f"Unsupported receiver configuration: {session}")
        parsed_time(meta["started_utc"])
        session_config(meta)
        sessions[session] = (meta, raw)
    sources = {"spectrum/" + filename: sha(data)}
    sources.update({f"sessions/{s}.json": sha(raw) for s, (_, raw) in sessions.items()})
    aux = {}
    # UTC file membership follows each logger's timestamp convention.
    telemetry = root / "telemetry" / filename
    if telemetry.exists():
        raw = read_prefix(telemetry, partial)
        csv_rows(raw, TELEMETRY_HEADER)
        aux["telemetry.csv"] = raw
        sources["telemetry/" + filename] = sha(raw)
    adc = root / "adc" / filename
    if adc.exists():
        raw = read_prefix(adc, partial)
        csv_rows(raw, ADC_HEADER)
        aux["adc.csv"] = raw
        sources["adc/" + filename] = sha(raw)
    events = root / "events.csv"
    if events.exists():
        raw = read_prefix(events, True)
        rows = [r for r in csv_rows(raw, EVENT_HEADER)
                if parsed_time(r[0]).date() == day]
        output = io.StringIO(newline="")
        w = csv.writer(output)
        w.writerow(EVENT_HEADER)
        w.writerows(rows)
        aux["events.csv"] = output.getvalue().encode()
        sources["events.csv (selected UTC day)"] = sha(aux["events.csv"])
    return table, sessions, sources, aux, len(data)


def analyze_day(root, output, day, partial=False, latitude=LATITUDE, longitude=LONGITUDE):
    table, session_meta, sources, aux, source_size = collect_inputs(root, day, partial)
    astro_meta = context_metadata(latitude, longitude)
    identity = sha(json.dumps([VERSION, ARCHIVE_SCHEMA, DIGEST_SCHEMA, astro_meta, sources],
                              sort_keys=True).encode())
    target = output / str(day) / identity[:20]
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        manifest = json.loads((target / "manifest.json").read_text())
        if manifest["input_id"] != identity:
            raise RuntimeError("Archive identity collision")
        for name, digest in manifest["output_sha256"].items():
            if sha((target / name).read_bytes()) != digest:
                raise RuntimeError(f"Existing output failed checksum: {name}")
        return target

    starts, ends = utc_us(table, "start_utc"), utc_us(table, "end_utc")
    day_start = int(dt.datetime.combine(day, dt.time(), UTC).timestamp()) * US
    day_end = day_start + 86400 * US
    if np.any((starts < day_start) | (starts >= day_end)):
        raise ValueError("Spectrum row outside source UTC day")
    if np.any(np.diff(starts) <= 0) or np.any(ends <= starts) or np.any(starts[1:] < ends[:-1]):
        raise ValueError("Non-monotonic, overlapping or duplicate spectrum timestamps")
    sessions = np.asarray(table["session"].to_pylist())
    means, stds, maxima = [np.column_stack([col(table, n) for n in BINS[s]]) for s in STATS]
    if not all(np.isfinite(a).all() for a in (means, stds, maxima)):
        raise ValueError("Non-finite spectrum values; source retained, analysis refused")
    if np.any(means <= 0) or np.any(stds < 0) or np.any(maxima < means):
        raise ValueError("Invalid spectral moments; source retained, analysis refused")
    elapsed, weights = col(table, "elapsed_s"), col(table, "fft_count")
    samples, coverage = col(table, "iq_samples"), col(table, "coverage_ratio")
    if not np.all(np.isfinite(elapsed) & np.isfinite(coverage) & (elapsed > 0) & (weights > 0)):
        raise ValueError("Invalid integration metadata")
    counters = [col(table, n) for n in ("adc_rail_count", "dropped_blocks",
                                        "dropped_blocks_total", "queue_depth")]
    rails, drops, total_drops, queue = counters
    if any(np.any(a < 0) for a in counters):
        raise ValueError("Negative receiver counter")
    quality = ((coverage >= .99) & (coverage <= 1.01) & (rails == 0) &
               (drops == 0) & (samples == weights * 2048) &
               (np.abs(coverage - samples/(elapsed*2_048_000)) < 2e-6))
    info = {session: session_config(meta) for session, (meta, _) in session_meta.items()}
    config = np.array([info[s][0] for s in sessions])
    modes = np.array([info[s][1] for s in sessions])
    config_known = np.array([info[s][2] for s in sessions])
    adc_ok = adc_matches(aux.get("adc.csv"), starts, ends, sessions, samples, config, modes, partial)
    # Preserve the legacy Publisher contract: quality_ok is the pre-warmup
    # observation eligibility gate. Report physical acquisition quality separately.
    acquisition_quality = quality.copy()
    quality &= modes == "observation"
    warmup = np.zeros(len(starts), dtype=bool)
    for session, (meta, _) in session_meta.items():
        began = parsed_time(meta["started_utc"]).timestamp() * US
        warmup |= (sessions == session) & (starts < began + WARM_UP_S*US)
    eligible = quality & ~warmup
    background = db(np.median(means[:, MASK], axis=1))
    peak_count = np.zeros(len(starts), dtype=np.int64)
    peak_excess = np.full(len(starts), np.nan)
    peak_hz = np.zeros(len(starts), dtype=np.int64)
    for session in session_meta:
        same = sessions == session
        ref = same & eligible
        if ref.sum() < 60:
            continue
        # Provisional same-day, same-session reference; not a detection probability.
        excess = db(maxima[same][:, MASK] / np.median(maxima[ref][:, MASK], axis=0))
        peak_count[same] = (excess > 6).sum(axis=1)
        peak_excess[same] = excess.max(axis=1)
        peak_hz[same] = FREQ[MASK][excess.argmax(axis=1)]
    candidates = quality & np.isfinite(peak_excess) & (peak_count >= 30)
    lst, sun, astro_warnings = astronomy(starts, ends, latitude, longitude)
    period_rows = list(periodicity(starts, sessions, background, eligible))
    states, tone, state_rows = noise_states(starts, sessions, background, eligible,
                                            candidates, period_rows, groups, parsed_time)
    narrow = list(narrowband(starts, ends, sessions, means, background, eligible,
                             candidates, FREQ, MASK))

    with tempfile.TemporaryDirectory(dir=target.parent, prefix=".stage-") as temp:
        stage = Path(temp) / "result"
        stage.mkdir()
        digest = stage / "digest"
        digest.mkdir()
        write_parquet(table, stage / "spectrum.parquet", verify=True)
        for name, data in aux.items():
            (digest / name).write_bytes(data)
        (digest / "sessions").mkdir()
        for session, (_, raw) in session_meta.items():
            (digest / "sessions" / f"{session}.json").write_bytes(raw)
        fields = ["start_utc", "end_utc", "session", "background_db_rel",
                  "quality_ok", "warmup", "coverage_ratio", "adc_rail_count",
                  "dropped_blocks", "queue_depth", "peak_bins_gt6db", "peak_excess_db",
                  "config_id", "config_known", "mode", "acquisition_quality_ok", "eligible",
                  "adc_diagnostics_available", "lst_hours", "sun_altitude_deg",
                  "noise_state", "periodic_hour_flag"]
        write_csv(digest / "background.csv", fields,
                  ([timestamp(starts[i]), timestamp(ends[i]), sessions[i], background[i],
                    int(quality[i]), int(warmup[i]), coverage[i], rails[i], drops[i],
                    queue[i], peak_count[i] if np.isfinite(peak_excess[i]) else "",
                    peak_excess[i] if np.isfinite(peak_excess[i]) else "",
                    config[i], int(config_known[i]), modes[i], int(acquisition_quality[i]), int(eligible[i]),
                    int(adc_ok[i]), f"{lst[i]:.8f}", f"{sun[i]:.6f}", states[i], tone[i]]
                   for i in range(len(starts))))
        rows = []
        for bucket, session, indices in groups(starts, sessions, 900):
            q = indices[eligible[indices]]
            values = np.percentile(background[q], [10, 20, 50]) if len(q) else [""]*3
            rows.append([timestamp(bucket), session, len(indices), len(q), *values])
        write_csv(digest / "envelope.csv",
                  ["window_start_utc", "session", "records", "eligible", "p10_db_rel",
                   "p20_db_rel", "median_db_rel"], rows)
        spectral_rows, moments = [], []
        for bucket, session, indices in groups(starts, sessions, 300):
            q = indices[eligible[indices]]
            if not len(q):
                continue
            spectral_rows.append((int(bucket), session, len(indices), len(q), int(weights[q].sum())))
            moments.append(np.concatenate(grouped_spectrum(means[q], stds[q], maxima[q], weights[q])))
        # Flat columns with stable names, same units as the acquisition archive.
        matrix = np.asarray(moments, dtype=np.float64).reshape(-1, len(HEADER)-len(META))
        spectrum5 = pa.table({
            "window_start_utc": pa.array([r[0] for r in spectral_rows], type=TS),
            "session": pa.array([r[1] for r in spectral_rows], type=pa.string()),
            "records": pa.array([r[2] for r in spectral_rows], type=pa.int64()),
            "eligible": pa.array([r[3] for r in spectral_rows], type=pa.int64()),
            "fft_count": pa.array([r[4] for r in spectral_rows], type=pa.int64()),
            **{name: pa.array(matrix[:, j], type=pa.float64())
               for j, name in enumerate(HEADER[len(META):])}
        }).replace_schema_metadata({b"bro.schema": b"bro.spectrum5min/1",
                                    b"bro.units": b"relative linear power per FFT bin",
                                    b"bro.digest_schema": DIGEST_SCHEMA.encode()})
        write_parquet(spectrum5, digest / "spectrum_5min.parquet")
        write_csv(digest / "periodicity.csv",
                  ["window_start_utc", "session", "rank", "records", "period_s",
                   "amplitude_pp_db", "partial_r2"],
                  period_rows)
        write_csv(digest / "allan.csv", ["session", "tau_nominal_s", "pairs", "deviation_db"],
                  ([session, *row] for session in session_meta
                   for row in allan(ends, sessions, background, eligible & (sessions == session), starts)))
        write_csv(digest / "noise_states.csv",
                  ["window_start_utc", "session", "records", "eligible", "noise_state",
                   "periodic_hour_flag", "session_p20_db_rel"],
                  ([timestamp(bucket), *row] for bucket, *row in state_rows))
        write_csv(digest / "allan_quiet.csv",
                  ["session", "tau_nominal_s", "pairs", "deviation_db"],
                  ([session, *row] for session in session_meta
                   for row in allan(ends, sessions, background,
                       eligible & (states == "quiet_candidate") & (sessions == session), starts)))
        write_csv(digest / "narrowband.csv",
                  ["start_utc", "end_utc", "session", "config_id", "first_hz", "last_hz",
                   "peak_hz", "shape_excess_db"],
                  ([timestamp(starts[i]), timestamp(ends[i]), sessions[i], config[i], lo, hi, peak, ex]
                   for i, lo, hi, peak, ex in narrow))
        write_csv(digest / "anomalies.csv",
                  ["start_utc", "end_utc", "session", "warmup", "bins_gt6db",
                   "max_excess_db", "peak_hz"],
                  ([timestamp(starts[i]), timestamp(ends[i]), sessions[i], int(warmup[i]),
                    peak_count[i], peak_excess[i], peak_hz[i]] for i in np.flatnonzero(candidates)))
        # Retain exact full-resolution spectra for candidate records in digest;
        # arbitrary surrounding windows remain available in the daily archive.
        write_parquet(table.filter(pa.array(candidates)), digest / "anomaly_records.parquet")
        gaps = starts[1:] - ends[:-1]
        span = np.maximum(0, np.minimum(ends, day_end) - starts).sum() / US
        ntp = {}
        if "telemetry.csv" in aux:
            for row in csv_rows(aux["telemetry.csv"], TELEMETRY_HEADER):
                ntp[row[4]] = ntp.get(row[4], 0) + 1
        summary = {
            "analyzer_version": VERSION, "archive_schema": ARCHIVE_SCHEMA,
            "digest_schema": DIGEST_SCHEMA, "date_utc": str(day), "input_id": identity,
            "numpy_version": np.__version__, "pyarrow_version": pa.__version__,
            "astronomy": astro_meta, "astronomy_warnings": astro_warnings,
            "noise_state_method": STATE_METHOD, "narrowband_method": NARROW_METHOD,
            "narrowband_candidate_intervals": len(set(i for i, *_ in narrow)),
            "narrowband_candidate_groups": len(narrow),
            "acquisition_quality_ok_records": int(acquisition_quality.sum()),
            "test_mode_records": int(np.count_nonzero(modes != "observation")),
            "adc_diagnostics_records": int(adc_ok.sum()),
            "noise_state_counts": {str(v): int(np.count_nonzero(states == v)) for v in set(states)},
            "source_sha256": sources, "source_csv_bytes": source_size,
            "archive_parquet_bytes": (stage / "spectrum.parquet").stat().st_size,
            "source_start_utc": timestamp(starts[0]), "source_end_utc": timestamp(ends[-1]),
            "records": len(starts), "sessions": sorted(session_meta),
            "observed_seconds_in_utc_day": float(span),
            "missing_seconds_in_utc_day": float(max(0, 86400-span)),
            "gaps_between_records": int(np.count_nonzero(gaps)),
            "gap_seconds": float(gaps.sum()/US), "coverage_min": float(coverage.min()),
            "coverage_max": float(coverage.max()), "adc_rail_count": int(rails.sum()),
            "application_dropped_blocks": int(drops.sum()), "max_queue_depth": int(queue.max()),
            "quality_ok_records": int(quality.sum()), "warmup_records": int(warmup.sum()),
            "eligible_records": int(eligible.sum()), "ntp_status_counts": ntp,
            "mask_hz": MASK_HZ, "warmup_seconds": WARM_UP_S,
            "candidate_records": int(candidates.sum()),
            "background_median_db_rel": (float(np.median(background[eligible]))
                                         if eligible.any() and len(session_meta) == 1 else None),
            "session_statistics": {session: {
                "gain_db": float(meta["gain_db"]),
                "config_id": info[session][0], "mode": info[session][1],
                "config_known": info[session][2], "acquisition_version": meta["version"],
                "records": int((sessions == session).sum()),
                "eligible_records": int((eligible & (sessions == session)).sum()),
                "background_median_db_rel": (float(np.median(background[eligible & (sessions == session)]))
                    if (eligible & (sessions == session)).any() else None),
            } for session, (meta, _) in session_meta.items()},
            "background_definition": "10log10(median linear mean power, unmasked bins)",
            "anomaly_definition": "same-session daily median max reference; >6 dB in >=30 unmasked bins; unclassified",
            "notes": ["Relative uncalibrated power, not dBm.",
                      "UTC day uses row start; prior-day cross-midnight records are not included. Coverage counters do not prove absence of USB loss.",
                      "Only quality-ok, post-warmup observation-mode records in envelope, 5-min spectra, period fits and Allan.",
                      "quality_ok includes observation mode; acquisition_quality_ok is the hardware/coverage gate.",
                      "Noise state and narrowband thresholds are exploratory, not proof of RFI or astronomical origin.",
                      "Legacy configuration IDs isolate sessions; unknown hardware states are not inferred.",
                      "Missing ADC sidecar is reported, not reconstructed.",
                      "NTP and events are retained separately; unknown NTP is not proof of clock error.",
                      "Anomaly references vary by daily session; not a calibrated detector.",
                      "Candidate records are not IQ or proof of simultaneous maxima or astronomical origin."]
        }
        write_json(digest / "summary.json", summary)
        packed = stage / f"BRO_{day}_digest.zip"
        with zipfile.ZipFile(packed, "w", compression=zipfile.ZIP_DEFLATED,
                             compresslevel=3) as z:
            for path in sorted(digest.rglob("*")):
                if path.is_file():
                    z.write(path, path.relative_to(digest),
                            compress_type=zipfile.ZIP_STORED if path.suffix == ".parquet"
                            else zipfile.ZIP_DEFLATED)
        # A manifest protects the complete output revision; original CSV remains untouched.
        files = [p for p in stage.rglob("*") if p.is_file()]
        manifest = {"input_id": identity, "analyzer_version": VERSION,
                    "archive_schema": ARCHIVE_SCHEMA, "digest_schema": DIGEST_SCHEMA,
                    "source_sha256": sources, "astronomy": astro_meta,
                    "output_sha256": {p.relative_to(stage).as_posix(): sha(p.read_bytes()) for p in files}}
        write_json(stage / "manifest.json", manifest)
        stage.rename(target)
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=Path.home() / "BRO/monitoring")
    parser.add_argument("--output-dir", type=Path, default=Path.home() / "BRO/analysis")
    parser.add_argument("--date", default="yesterday", help="YYYY-MM-DD, yesterday, today, or all")
    parser.add_argument("--partial", action="store_true", help="Allow a snapshot of the active UTC day")
    parser.add_argument("--latitude", type=float, default=LATITUDE, help="Station latitude (default rounded village)")
    parser.add_argument("--longitude", type=float, default=LONGITUDE, help="Station longitude (default rounded village)")
    args = parser.parse_args()
    today = dt.datetime.now(UTC).date()
    root, output = args.data_dir.expanduser().resolve(), args.output_dir.expanduser().resolve()
    if output == root or root in output.parents or output in root.parents:
        parser.error("Output and acquisition directories must be disjoint")
    if args.date == "all":
        days = sorted(dt.date.fromisoformat(p.stem.removeprefix("BRO_"))
                      for p in (root / "spectrum").glob("BRO_????-??-??.csv"))
        days = [d for d in days if d < today or (args.partial and d == today)]
    else:
        dates = {"yesterday": today - dt.timedelta(days=1), "today": today}
        days = [dates[args.date] if args.date in dates else dt.date.fromisoformat(args.date)]
    if not days:
        parser.error("No source days found")
    if any(d > today or (d == today and not args.partial) for d in days):
        parser.error("Active UTC day requires --partial; future dates are not supported")
    pa.set_cpu_count(1)
    pa.set_io_thread_count(1)
    output.mkdir(parents=True, exist_ok=True)
    with (output / ".analyzer.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for day in days:
            target = analyze_day(root, output, day, partial=args.partial, latitude=args.latitude, longitude=args.longitude)
            print(f"{day}: {target / f'BRO_{day}_digest.zip'}")


if __name__ == "__main__":
    main()
