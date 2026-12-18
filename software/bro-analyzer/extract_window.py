#!/usr/bin/env python3
"""Export full-resolution archived spectrum records overlapping a UTC window."""
import argparse
import datetime as dt
import json
from pathlib import Path
import tempfile

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from analyze import ARCHIVE_SCHEMA, VERSION, parsed_time, sha, utc_us, write_parquet


def extract(archives, at, minutes, output):
    if not 0 < minutes <= 1440:
        raise ValueError("Window half-width must be in (0, 1440] minutes")
    start = at - dt.timedelta(minutes=minutes)
    end = at + dt.timedelta(minutes=minutes)
    tables, source_hashes = [], []
    for path in archives:
        pf = pq.ParquetFile(path)
        if pf.schema_arrow.metadata.get(b"bro.schema") != ARCHIVE_SCHEMA.encode():
            raise ValueError(f"Unsupported archive: {path}")
        table = pq.read_table(path, filters=[("start_utc", "<", end),
                                            ("end_utc", ">", start)], use_threads=False)
        tables.append(table)
        source_hashes.append(sha(path.read_bytes()))
    merged = pa.concat_tables(tables).sort_by([("start_utc", "ascending")])
    if not len(merged):
        raise ValueError("No matching records")
    if np.any(np.diff(utc_us(merged, "start_utc")) <= 0):
        raise ValueError("Overlapping archive revisions: select one per UTC date")
    metadata = dict(merged.schema.metadata)
    metadata.pop(b"bro.source_sha256", None)
    metadata.update({b"bro.export": b"utc-window/1", b"bro.analyzer_version": VERSION.encode(),
                     b"bro.archive_sha256": json.dumps(source_hashes).encode(),
                     b"bro.window_start": start.isoformat().encode(),
                     b"bro.window_end": end.isoformat().encode()})
    merged = merged.replace_schema_metadata(metadata)
    if output.exists():
        raise FileExistsError(output)
    if output.suffix != ".parquet":
        raise ValueError("Output must end in .parquet")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        staged = Path(tmp)/"window.parquet"
        write_parquet(merged, staged, verify=True)
        # Exclusive destination; do not overwrite existing archive or export.
        output.hardlink_to(staged)
    return len(merged)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, nargs="+", required=True)
    parser.add_argument("--at", required=True, help="ISO 8601 timestamp with timezone")
    parser.add_argument("--minutes", type=float, default=5, help="Half-width in minutes")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(f"{extract(args.archive, parsed_time(args.at), args.minutes, args.output)} records: {args.output}")


if __name__ == "__main__":
    main()
