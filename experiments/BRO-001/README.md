# BRO-001 — Antenna connection test

Date: 2026-12-15. Status: completed.

## Method

RTL-SDR Blog V4 and SDR++ at 20.100 MHz, 2.4 MS/s, fixed gain 20.7 dB, tuner and RTL AGC disabled. The antenna was connected, disconnected, then reconnected, without changing receiver or display settings.

## Observations

| Condition | Approximate displayed level near 20 MHz |
|---|---:|
| A — 21 m wire connected | -84 dB |
| B — Wire disconnected | -93 dB |
| C — Wire reconnected | -82 dB |

Values are visual estimates from the SDR++ screenshots, not calibrated power readings. A rise of approximately 9–11 dB was observed with the antenna connected.

## Interpretation

Connecting the antenna reproducibly increased the displayed noise floor and revealed narrowband signals. This supports the presence of substantial antenna-coupled energy, but does not establish its origin or the receiver's absolute sensitivity. The disconnected input was not terminated with a documented 50-ohm load. No astronomical emission was identified.
