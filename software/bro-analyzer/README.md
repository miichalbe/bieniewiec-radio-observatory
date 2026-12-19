# BRO Analyzer 1.1

Independent, read-only analysis of BRO Radiometer 1.1/1.2 daily CSV files. No SDR access, no changes to acquisition, no astronomical classification.

## Install

On H20, place this directory at ~/BRO/software/bro-analyzer. Use a separate environment.

```sh
cd ~/BRO/software/bro-analyzer
python3 -m venv --system-site-packages ~/.venvs/bro-analyzer
~/.venvs/bro-analyzer/bin/python -m pip install -r requirements.txt
~/.venvs/bro-analyzer/bin/python -m unittest -v
```

## Run

Process the previous UTC day, manually at first:

```sh
cd ~/BRO/software/bro-analyzer
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 nice -n 10 ionice -c 3 \
  ~/.venvs/bro-analyzer/bin/python analyze.py
```

Default input: ~/BRO/monitoring. Default output: ~/BRO/analysis (separate from acquisition). CPU and Arrow I/O thread counts are limited in the analyzer. Low scheduling priority does not guarantee RF silence. Record start/end of processing in events.csv and prefer a documented daytime window.

- `--date 2026-12-17`: one UTC day.
- `--date all`: all available previous UTC days, one at a time.
- `--date today --partial`: explicitly allow a bounded snapshot of the active day. A partial trailing line is omitted; only complete CSV records are processed. A partial day is not a full daily observation.
- `--data-dir PATH --output-dir PATH`: analyze an offline copy (directories must be disjoint).

The script prints the exact path to the ZIP digest. Send that file for routine analysis, not the entire archive. The original CSVs remain intact.

## Archive and digest

See [SCHEMA.md](SCHEMA.md). Apache Parquet with Zstandard and float64 for every power statistic; UTC microsecond timestamps. No std columns removed. The archive retains all 911 input columns, with numeric (not lexical CSV) fidelity. After writing, the table is read back and checked against the parsed source. The original CSV is authoritative for byte-level fidelity.

Each output revision is keyed by source SHA-256 digests and analyzer/schema versions. Existing output revisions are reused only after checking their manifest hashes. New input creates a new revision. Do not mix schemas or reinterpret old measurements without an explicit versioned migration.

Obtain a full-resolution window from one or more archived days (select one revision per date):

```sh
~/.venvs/bro-analyzer/bin/python extract_window.py \
  --archive /path/to/spectrum.parquet \
  --at 2026-12-18T01:21:21Z --minutes 5 --output event.parquet
```

All calculations are relative and uncalibrated. The five-minute aggregation and candidate threshold are analysis choices, not a demonstration of astronomical origin. No automatic scheduling or data upload is installed.

## Analyzer 1.1 additions

Supports Radiometer 1.1 and 1.2 sessions in the same daily spectrum CSV. Original 911 columns, archive schema and existing Publisher-compatible digest fields are retained. The `quality_ok` observation gate now also excludes explicitly labelled test modes; the separate `acquisition_quality_ok` field reports the original hardware/coverage gate.

Additional observer context: local mean sidereal time (IAU 2006) and geometric solar altitude at the interval midpoint using Astropy and bundled IERS data; no network fetch. Default coordinates are rounded public Bieniewiec coordinates (52.02 N, 20.62 E, not a private station address). Override via `--latitude` and `--longitude` if needed. The location, method, libraries and IERS data version enter revision identity. Refresh the IERS package periodically and review warnings before interpreting the astronomical context. UTC remains authoritative.

Additional outputs: optional source ADC diagnostics, noise-state flags, quiet-candidate Allan, exploratory persistent narrowband candidates, plus configuration/mode in background.csv. No astronomical classification, no measured false-alarm rate. Legacy configurations are unknown beyond session settings and are kept separate per session.

Build a local multi-day profile explicitly after processing daily revisions (not part of the automatic publishing job):

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 nice -n 10 ionice -c 3 \
  ~/.venvs/bro-analyzer/bin/python build_profile.py
```

This writes versioned `lst_profile.parquet`, `utc_profile.parquet` and a manifest under ~/BRO/profiles. Auto-selection chooses the longest available compatible revision per past UTC date and rejects ambiguous ties. Use `--digest` with explicit one-per-date paths if necessary. Incomplete past days remain marked by observed duration/coverage; active UTC days excluded. LST profiles are stratified by configuration, relative noise state, solar class and hourly periodic flag. Quantiles are computed from the original full-cadence background samples, not averaged daily percentiles; day-median IQR is descriptive variability, not statistical confidence. No mixing gains or unsupported hardware configurations.
