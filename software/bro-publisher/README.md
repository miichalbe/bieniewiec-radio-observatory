# BRO Publisher 1.0

Static, public visualisations of BRO Analyzer 1.0 results. The acquisition service and archive are unchanged.

- Daily PNG: background and 15-minute P20/median, 5-minute mean spectrum, FFT-weighted daily spectrum, strongest hourly period fit, data quality. Common colour limits at the initial gain; labels indicate actual plotted scale.
- Event PNG: up to three post-warm-up candidate groups ranked by peak excess; records within 60 s in the same session form one group. Context ±5 minutes within the same UTC day/session, max-hold relative to the daily session reference. No classification or simultaneous-maxima assertion.
- PNG budgets: 500 KiB daily, 250 KiB/event; palette quantisation affects the PNG only, not measurement data.
- Only allowlisted derived fields and plots are published. Raw CSV/Parquet, session files, telemetry and free-text event logs remain local.
- The active UTC date is refused by default. Previous dates may have incomplete coverage; records are assigned by UTC start. The index identifies near-full coverage (<15 s unobserved), not guaranteed hardware-level continuity. A shorter snapshot cannot replace a longer published date.

## Install / preview

Use a separate virtual environment on H20:

```sh
python3 -m venv --system-site-packages ~/.venvs/bro-publisher
~/.venvs/bro-publisher/bin/python -m pip install -r requirements.txt
~/.venvs/bro-publisher/bin/python -m unittest -v
```

Generate a local preview using an existing Analyzer revision:

```sh
~/.venvs/bro-publisher/bin/python publish.py \
  --digest /path/to/BRO_YYYY-MM-DD_digest.zip \
  --archive /path/to/spectrum.parquet \
  --site /tmp/bro-preview
```

Without the optional archive, only the daily plot is generated; event plots require matching archive data. The source hash and row timestamps must match. Do not use --allow-partial for automatic public updates.

## Daily publishing

Clone this repository into ~/BRO/publication (branch main), configure a repository-scoped write credential on H20 and set a verified GitHub noreply commit email on that clone. Copy software/bro-publisher to ~/BRO/software/bro-publisher; keep the Analyzer and its virtual environment in their existing locations. Enable GitHub Pages from main /docs.

Use run_daily.sh as ExecStart of the existing bro-analyzer.service (Type=oneshot; retain priorities and timer). It uses the exact digest revision returned by Analyzer and refuses a dirty publication checkout. Failed publication is reported by the service; it never restarts/stops acquisition. Processing/publishing at noon may introduce interference; start and end times are recorded in events.csv. No forced pushes or uploads of acquisition archives.

For a failed push, inspect ~/BRO/publication (git status) and the service journal before retrying. Do not delete the archive or rewrite publication history automatically.
