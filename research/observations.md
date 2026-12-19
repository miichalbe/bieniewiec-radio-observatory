# Observation log

| ID | Date | Subject |
|---|---|---|
| [BRO-001](#bro-001) | 2026-12-15 | Antenna comparison |
| [BRO-002](#bro-002) | 2026-12-15 | HF interference during PC operation |
| [BRO-003](#bro-003) | 2026-12-15–16 | Overnight HF recording |
| [BRO-004](#bro-004) | 2026-12-16 | Daytime HF recording |

## BRO-001

**Antenna connection test**

Date: 2026-12-15. Status: completed.

### Method

RTL-SDR Blog V4 and SDR++ at 20.100 MHz, 2.4 MS/s, fixed gain 20.7 dB, tuner and RTL AGC disabled. The antenna was connected, disconnected, then reconnected, without changing receiver or display settings.

### Observations

| Condition | Approximate displayed level near 20 MHz |
|---|---:|
| A — 21 m wire connected | -84 dB |
| B — Wire disconnected | -93 dB |
| C — Wire reconnected | -82 dB |

Values are visual estimates from the SDR++ screenshots, not calibrated power readings. A rise of approximately 9–11 dB was observed with the antenna connected.

### Interpretation

Connecting the antenna reproducibly increased the displayed noise floor and revealed narrowband signals. This supports the presence of substantial antenna-coupled energy, but does not establish its origin or the receiver's absolute sensitivity. The disconnected input was not terminated with a documented 50-ohm load. No astronomical emission was identified.

## BRO-002

**Local interference observation**

Date: 2026-12-15. Status: completed.

### Acquisition

```bash
rtl_power -f 19.4M:20.8M:5k -g 20.7 -i 10s -e 30m BRO-002.csv
```

Source: `BRO-002.csv`; derived plot: `BRO-002-analiza.png`. Both files were retained separately from this repository at the time of writing.

The CSV contains 180 rows at 10-second intervals, from 21:07:56 to 21:37:46 CET (20:07:56–20:37:46 UTC). Reported frequency step: 2734.38 Hz; 513 power values per row, 92,340 total. The requested 5 kHz bin size was not the actual output step.

### Event log

| UTC | CET | Event |
|---|---|---|
| 20:14 | 21:14 | Test computer switched on |
| 20:19 | 21:19 | Test workload launched |
| 20:32 | 21:32 | Test computer switched off |
| 20:48 | 21:48 | secondary device switched off, outside the recorded interval |

secondary device switch-on time is unknown. Its contribution cannot be isolated with this recording.

### Analysis

The median of reported spectral levels within 19.55–20.65 MHz was calculated for each time window, avoiding the band edges and excluding transition minutes.

| Window (CET) | Condition | Median (relative dB) |
|---|---|---:|
| 21:08–before 21:14 | Before PC switch-on | -33.61 |
| 21:15–before 21:19 | PC on | -33.61 |
| 21:20–before 21:32 | Test workload running | -33.58 |
| 21:33–end of record | After PC switch-off | -36.08 |

The median decreased by approximately 2.5 dB after switch-off. The change is especially apparent between the rows timestamped 21:32:26 and 21:32:36 CET. Comparing per-frequency medians for the test workload and post-shutdown windows, the difference reaches about 5.8 dB in some bins within the selected band.

### Interpretation

The decline coincides with the reported PC shutdown. However, the absence of a comparable increase at switch-on, unknown concurrent device states and possible changes in propagation prevent attribution of the effect to the PC alone. These were relative, uncalibrated measurements; no astronomical emission was identified.

## BRO-003

**Overnight HF recording**

15–16 December 2026, 20:54–08:54 UTC. RTL-SDR Blog V4, outdoor wire, 20.7 dB gain.

```sh
TZ=UTC rtl_power -f 19.4M:20.8M:5k -g 20.7 -i 10s -e 12h BRO-003.csv
```

Preliminary analysis: recurring spectral comb with approximately 8.2 kHz spacing and quiet intervals of approximately 27–29 minutes; a persistent drifting feature near 20.05 MHz. Sources unresolved. No astronomical origin established.

## BRO-004

**Daytime HF recording**

16 December 2026, 10:25–15:25 UTC (approximately). Same receiver and antenna as BRO-003.

```sh
TZ=UTC rtl_power -f 19.4M:20.8M:5k -g 20.7 -i 2s -e 5h BRO-004.csv
```

Preliminary analysis: recurring spectral comb similar to BRO-003; ascending sweeps near 100 kHz/s recurring at approximately five-minute intervals, consistent with an ionospheric sounder but not independently identified. No clear sustained broadband change associated with portable device charging. No astronomical origin established.
