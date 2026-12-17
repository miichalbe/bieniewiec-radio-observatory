# BRO-003 — Overnight HF recording

15–16 December 2026, 20:54–08:54 UTC. RTL-SDR Blog V4, outdoor wire, 20.7 dB gain.

```sh
TZ=UTC rtl_power -f 19.4M:20.8M:5k -g 20.7 -i 10s -e 12h BRO-003.csv
```

Preliminary analysis: recurring spectral comb with approximately 8.2 kHz spacing and quiet intervals of approximately 27–29 minutes; a persistent drifting feature near 20.05 MHz. Sources unresolved. No astronomical origin established.
