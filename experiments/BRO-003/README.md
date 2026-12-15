# BRO-003 — Overnight spectral power recording

Started: 2026-12-15, evening local time. Status: in progress at last report.

## Acquisition

```bash
TZ=UTC rtl_power -f 19.4M:20.8M:5k -g 20.7 -i 10s -e 12h BRO-003.csv
```

The operator confirmed recording had begun. The command above is the agreed configuration; actual start/end timestamps and output have not yet been checked.

- Receiver: RTL-SDR Blog V4.
- Antenna: existing 21 m long wire.
- Requested range: 19.4–20.8 MHz.
- Fixed gain: 20.7 dB.
- Integration interval: 10 s.
- Requested duration: 12 h.
- Requested timestamp convention: UTC.

## Conditions reported at start

The test computer and secondary device were off. Other equipment remained on. H20 remained running for acquisition; the actual sleep-prevention settings and subsequent changes to devices or lighting have not yet been confirmed.

## Results

No dataset has been examined yet. No observations or conclusions are recorded.
