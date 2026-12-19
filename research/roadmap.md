# Roadmap

Recorded 2026-12-18; updated 2026-12-19. These are deferred tasks and untested possibilities, not commitments or findings. Preserve the initial 72-hour observation (2026-12-17 10:17:10 UTC to 2026-12-20 10:17:10 UTC) before changing the acquisition setup. Review all items after that period; document interventions in UTC, retain the baseline and change one variable at a time for controlled comparisons.

## Planned maintenance — 2026-12-20

Target: 12:00 UTC (13:00 CET), after the initial 72-hour observation ends at 10:17:10 UTC and the daily analysis/publication scheduled for 11:00 UTC has finished. No acquisition changes are planned before this window.

- [ ] Preserve the reference recordings and back up the installed software and service configuration.
- [ ] Stop acquisition gracefully, temporarily prevent its automatic startup, and shut down H20.
- [ ] Connect H20 to UPS-backed power and restart.
- [ ] Install and test Radiometer 1.2 and Analyzer 1.1; retain the previous versions for rollback.
- [ ] Prepare, test and deploy Publisher 1.1 in the same maintenance window. Add a lightweight, versioned public science digest to the daily publication; verify compatibility with Analyzer 1.0/1.1 and inspect the allowlisted output before publishing. Retain Publisher 1.0 for rollback. Do not upload private operational logs or full archives.
- [ ] Resume continuous observation at a fixed gain of 28.0 dB (previously 20.7 dB), with AGC disabled, unchanged analysis band and updated hardware/configuration metadata. Restore automatic startup.
- [ ] Verify the new session, ADC diagnostics, coverage, dropped blocks, clock synchronisation and compatibility with daily analysis/publication. Confirm the next scheduled cycle separately.
- [ ] Record the interruption, restart, configuration and verification results in UTC; distinguish receiver warm-up from subsequent observations.

This maintenance intentionally combines power, software and gain changes. Treat the subsequent observations as a new configuration, not as an isolated test of UPS or gain effects. No sensitivity improvement is assumed.

## Instrument and antenna

- [ ] **UPS:** move H20 and its receiver to UPS-backed power. Schedule a brief, graceful station shutdown after the initial observation, preferably around local noon. Record the power interruption, new session and power configuration; verify acquisition and timing after restart. The scheduled maintenance combines UPS and gain changes; subsequent controlled comparisons would be needed to isolate their effects.
- [ ] **Gain sweep:** compare 20.7, 28.0 and 36.4 dB (available tuner steps). Check relative power, ADC utilisation, spectral artefacts and overload; retain a fixed gain within each observation. Do not equate higher indicated power with improved astronomical sensitivity, or splice different gains with a simple offset.
- [ ] **Reference dipole:** compare the existing 17 m wire with a horizontal half-wave dipole for 49.550 MHz (initial arm length about 1.44 m each, with suitable feed and common-mode suppression). Antenna response is not yet characterised.
- [ ] **Receiver spur:** test the suspected fs/8 feature near 49.594 MHz by changing sample rate or tuner center while preserving the analysis band. See [analysis protocol](methodology.md).
- [ ] **USB extension:** if a shielded 0.5–1.5 m USB data extension is available, compare direct connection with the extension using the same H20 port and unchanged RF settings. Perform around local noon (11:00 UTC in December); log the session boundary and allow for warm-up. No improvement assumed.
- [ ] **Local coupling:** if warranted, compare cable routing, common-mode chokes or receiver/computer separation, one change at a time. Do not attach an unverified external earth wire to the receiver.
- [ ] **Receiver temperature:** consider an independent temperature sensor near the receiver; CPU temperature is not a substitute. Check any added electronics for interference.

## Acquisition software (Radiometer 1.2)

Implemented in repository 2026-12-19; hardware deployment/verification pending.

- [x] **Configurable gain:** add an optional CLI argument (e.g. `--gain-db 28.0`), defaulting to 20.7 dB. Validate supported tuner gains and record the actual gain in session metadata. Keep AGC disabled and gain fixed during each session.
- [x] **Configuration and mode:** record a stable `config_id` and observation/test mode, distinct from session ID, with actual RF, antenna, USB and power configuration. Add machine-readable UTC event types for gain, hardware, software, power and mode changes. Flag intervals spanning changes; exclude tests from scientific background statistics.
- [x] **ADC diagnostics:** record I/Q RMS, DC offsets and utilisation statistics alongside rail counts without continuous IQ storage. Keep the existing spectral statistics.
- [x] **Versioned transition:** preserve all earlier CSV and Parquet data. Handle old and new schemas explicitly; do not append incompatible headers to the same daily file. Test on offline/synthetic input and distinguish unknown historical metadata from known values.
- [ ] **Time telemetry:** consider recording `chronyc tracking` offset and synchronization quality at a low rate if useful; retain NTP. Millisecond clock offset is not presently a limiting factor for the 10.24 s measurements.
- [ ] **Periodic modulation:** investigate the drifting ~121–125 s component and association with `systemd-timedated`; consider less intrusive status polling. Cause remains unconfirmed.

## Analysis (Analyzer 1.1)

Implemented and tested offline 2026-12-19; H20 deployment pending. Multi-day profile is a separate local command, not a scheduled publication.

- [x] **Astronomical context:** derive local sidereal time (LST) and solar altitude from UTC and station location in the analysis stage; version the calculation. Use solar altitude as a selection variable, not a mandatory darkness filter.
- [x] **Noise-state segmentation (exploratory flags):** flag quiet, elevated, impulsive and periodic-modulation states in five-minute windows using documented, testable criteria. Retain all data, state confidence and unknown states; compare P10/P20 and median without assuming quiet data are astronomical.
- [x] **Multi-day sidereal profile:** accumulate a versioned `lst_profile.parquet` by LST, configuration and noise state, with counts, independent observation days, coverage, P10/median/P90 and uncertainty. Compare sidereal vs solar/UTC repetition, accounting for changes in sampling and configuration; do not merge daily percentiles by simple averaging. Reprocess historical records when possible.
- [x] **Allan deviation:** compare whole-day and quiet-state results for contiguous eligible runs, with pair counts.
- [x] **Exploratory narrowband detector:** separate 1–5-bin candidates using a same-session spectral reference, masks and adjacent-record recurrence. No calibrated false-alarm probability.
- [ ] **Transient follow-up:** validate thresholds and false-alarm rates; compare candidate bursts with independent solar observations. Consider triggered IQ only if needed; full historical IQ is not available. No astronomical classification assumed.
- [ ] **Reporting:** evaluate publication of multi-day/weekly summaries in addition to the daily digest. Keep raw spectral archives local and preserve reproducible source/version metadata.

## Publication and data access

- [x] **Daily publication:** published the 2026-12-18 UTC observation summary and plots on 2026-12-19; verified the new files in the repository. Review the process after the baseline.
- [ ] **Publisher 1.1 — public science digest:** scheduled for the 2026-12-20 maintenance. Include the 10.24 s background series, five-minute numerical spectra, periodicity and stability statistics, candidate records, quality flags, available sidereal time and solar altitude, and versioned configuration/provenance metadata. Exclude free-text events, private telemetry, precise station coordinates and original CSV/Parquet archives. Preserve the authoritative local digest. Measure the actual payload size; aim for compact daily files and verify that the result can be retrieved and analysed independently. Historical missing fields must be explicit.
- [ ] **Data access:** consider automated snapshots or remote storage/access (e.g. H20, Google Drive, OVH) if manual transfer becomes limiting. No storage architecture selected.

## Not planned

- **Matched 50 Ω terminator test:** removed from the active plan on 2026-12-19. Gain comparisons remain relative; receiver/external noise separation and absolute calibration are not established.
