# Open ideas

Recorded 2026-12-18. These are untested possibilities, not a roadmap. Defer changes to the acquisition setup until the initial 72-hour observation is complete; preserve the reference dataset and document subsequent interventions in UTC.

## Instrument and antenna

- [ ] **Matched input reference:** compare antenna / 50 Ω terminator / antenna at fixed gain and frequency (e.g. 20 minutes each, Bias T off). Estimate the contribution of external noise, not its astronomical fraction.
- [ ] **Gain sweep:** compare 20.7, 28.0 and 36.4 dB (available tuner steps). Check relative power, ADC utilisation, spectral artefacts and overload; retain a fixed gain within each observation.
- [ ] **Reference dipole:** compare the existing 17 m wire with a horizontal half-wave dipole for 49.550 MHz (initial arm length about 1.44 m each, with suitable feed and common-mode suppression). Antenna response is not yet characterised.
- [ ] **Receiver spur:** test the suspected fs/8 feature near 49.594 MHz by changing sample rate or tuner center while preserving the analysis band. See [analysis protocol](../analysis/README.md).
- [ ] **Local coupling:** if warranted, compare cable routing, common-mode chokes or receiver/computer separation, one change at a time. Do not attach an unverified external earth wire to the receiver.

## Software and analysis

- [ ] **ADC diagnostics:** record raw I/Q RMS and sample-level utilisation statistics alongside existing rail counts, without storing continuous IQ.
- [ ] **Periodic modulation:** investigate the drifting ~121–125 s component and the association with `systemd-timedated`; consider less intrusive status polling while retaining NTP synchronisation. Cause remains unconfirmed.
- [ ] **Background and transient analysis:** compare median and P10/P20, Allan deviation, UTC vs sidereal repetition, and independent solar observations for candidate bursts. Consider triggered IQ only if needed.
- [ ] **Data access:** consider automated snapshots or remote storage/access (e.g. H20, Google Drive, OVH) if manual transfer becomes limiting. No storage architecture selected.
