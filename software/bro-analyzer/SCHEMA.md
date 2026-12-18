# Data contract — version 1

## Archive: bro.spectrum/1

- Apache Parquet 2.6, Zstandard level 3, 1024-row groups.
- One row per acquisition interval. All 911 source columns in original order.
- start_utc, end_utc: timestamp[us, UTC]; session: UTF-8 string.
- elapsed_s, coverage_ratio and all 900 spectral statistics: IEEE 754 float64.
- fft_count, iq_samples, adc_rail_count, dropped_blocks, dropped_blocks_total, queue_depth: int64.
- mean/std/max_<frequency_hz>_rel: relative linear power per FFT bin, population standard deviation for std. No dBm or absolute calibration. 49,400,000–49,699,000 Hz bin centers, spacing 1 kHz.
- Archive scope: records assigned to UTC date of start_utc (same as acquisition). Intervals crossing midnight belong to their starting date; daily coverage uses only the portion inside that date, not the previous day's tail.
- Session JSON retained unchanged, including actual tuner gain and settings. Telemetry and daily event records are retained in the digest. Source CSVs are never deleted or modified.
- Unsupported spectrum schema, receiver frequency grid, acquisition version or non-finite/invalid values cause explicit failure rather than silent conversion.

## Digest: bro.digest/1

| File | Definition |
|---|---|
| summary.json | Source hashes, exact UTC bounds, data/quality counts, per-session statistics, mask, algorithm and dependency versions |
| background.csv | Full cadence, 10 log10 of median linear mean power (297 unmasked bins), flags and candidate strength |
| envelope.csv | P10/P20/median in dB over UTC 15-minute windows, per session |
| spectrum_5min.parquet | Per-session UTC 5-minute grouped spectra (bro.spectrum5min/1); all 300 bins, mean, pooled population std and max, float64; weights are FFT counts |
| periodicity.csv | Hourly top three distinct exploratory sinusoidal fits in 80–600 s search range after linear trend; amplitude peak-to-peak in dB, partial R²; no statistical significance assertion |
| allan.csv | Per-session overlapping Allan deviation of dB background at nominal multiples of 10.24 s; only contiguous eligible runs; pair count |
| anomalies.csv | Candidate records: more than 6 dB above median max in at least 30 unmasked bins (same UTC day and session; at least 60 eligible reference records) |
| anomaly_records.parquet | Exact archived spectrum rows for all candidate intervals, not raw IQ |
| telemetry.csv, events.csv, sessions/ | Available source telemetry, UTC-day events, session metadata |

Archive includes even flagged records. Eligibility for background statistics: first 40 minutes of each session excluded; coverage 0.99–1.01, zero ADC rails/application drops, matching FFT/sample counts and reported coverage. Warm-up exclusion and mask (49.593–49.595 MHz) are provisional; neither modifies the archive. NTP status is reported separately. Unknown status is not evidence that the UTC clock drifted.

Daily candidates use a provisional relative reference; their counts should not be treated as comparable detection probabilities. Maxima across frequencies need not be simultaneous. No candidate is classified as astronomical. For surrounding intervals use extract_window.py on chosen archive revisions.

## Reproducibility

Per-day revision directory contains spectrum.parquet, digest/, the ZIP and manifest.json. Manifest includes SHA-256 of source inputs and output files. Day snapshot changes or version changes produce a separate revision. Schema and algorithm versions must be incremented on incompatible changes; old output is immutable by convention. No multi-day sidereal fit in v1.
