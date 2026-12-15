# BRO-002 — Local interference observation

Date: 2026-12-15. Status: completed.

## Acquisition

```bash
rtl_power -f 19.4M:20.8M:5k -g 20.7 -i 10s -e 30m BRO-002.csv
```

Source: `BRO-002.csv`; derived plot: `BRO-002-analiza.png`. Both files were retained separately from this repository at the time of writing.

The CSV contains 180 rows at 10-second intervals, from 21:07:56 to 21:37:46 CET (20:07:56–20:37:46 UTC). Reported frequency step: 2734.38 Hz; 513 power values per row, 92,340 total. The requested 5 kHz bin size was not the actual output step.

## Event log

| UTC | CET | Event |
|---|---|---|
| 20:14 | 21:14 | Test computer switched on |
| 20:19 | 21:19 | Test workload launched |
| 20:32 | 21:32 | Test computer switched off |
| 20:48 | 21:48 | secondary device switched off, outside the recorded interval |

secondary device switch-on time is unknown. Its contribution cannot be isolated with this recording.

## Analysis

The median of reported spectral levels within 19.55–20.65 MHz was calculated for each time window, avoiding the band edges and excluding transition minutes.

| Window (CET) | Condition | Median (relative dB) |
|---|---|---:|
| 21:08–before 21:14 | Before PC switch-on | -33.61 |
| 21:15–before 21:19 | PC on | -33.61 |
| 21:20–before 21:32 | Test workload running | -33.58 |
| 21:33–end of record | After PC switch-off | -36.08 |

The median decreased by approximately 2.5 dB after switch-off. The change is especially apparent between the rows timestamped 21:32:26 and 21:32:36 CET. Comparing per-frequency medians for the test workload and post-shutdown windows, the difference reaches about 5.8 dB in some bins within the selected band.

## Interpretation

The decline coincides with the reported PC shutdown. However, the absence of a comparable increase at switch-on, unknown concurrent device states and possible changes in propagation prevent attribution of the effect to the PC alone. These were relative, uncalibrated measurements; no astronomical emission was identified.
