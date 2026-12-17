# BRO-004 — Daytime HF recording

16 December 2026, 10:25–15:25 UTC (approximately). Same receiver and antenna as BRO-003.

```sh
TZ=UTC rtl_power -f 19.4M:20.8M:5k -g 20.7 -i 2s -e 5h BRO-004.csv
```

Preliminary analysis: recurring spectral comb similar to BRO-003; ascending sweeps near 100 kHz/s recurring at approximately five-minute intervals, consistent with an ionospheric sounder but not independently identified. No clear sustained broadband change associated with portable device charging. No astronomical origin established.
