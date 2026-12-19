# BRO Radiometer 1.2

Relative spectral power in 49.400–49.700 MHz (upper edge exclusive), 300 bins at 1 kHz spacing. RTL-SDR Blog V4, tuner 49.850 MHz, 2.048 MS/s, 2048-point Hann FFT, 10 s nominal integration (typically 10.24 s). Default fixed gain 20.7 dB. No absolute calibration.

## Run

Use the V4-compatible driver and existing Python environment with NumPy and pyrtlsdr. Run tests without opening the SDR:

```sh
~/.venvs/bro/bin/python -m unittest -v
```

Only one process may access the receiver. Stop the acquisition service before starting a hardware test. Example (not a command to run while the service is active):

```sh
~/.venvs/bro/bin/python monitor.py --gain-db 28.0 --mode observation --hardware-config ups-direct-usb-wire
```

Use a stable, accurate hardware label for antenna, USB and power configuration; change it when hardware changes. Use `--antenna` for actual antenna description when changed. Gain must be a supported tuner setting; actual gain is checked and recorded. Modes `gain_test` and `hardware_test` retain measurements but exclude them from observation statistics in Analyzer 1.1. A restart always starts a new session. Default data directory remains ~/BRO/monitoring. A separate data directory is useful for device tests; do not run two acquisition instances concurrently.

## Data

Daily UTC CSV files, session JSON, receiver log. **Spectrum schema unchanged from 1.1:** 911 columns (11 metadata fields; mean, population standard deviation and maximum linear relative power in 300 bins). Do not mix v1.0 and v1.1/1.2 schemas. Hann ENBW approximately 1.5 kHz. No audio or raw IQ storage.

New `adc/BRO_YYYY-MM-DD.csv` sidecar, keyed by UTC start/end and session, records config_id, mode, sample count, I/Q DC offset, RMS about ADC midpoint, population standard deviation about measured mean and peak absolute deviation, all in original 8-bit ADC codes relative to 127.5. Computed across all sampled IQ, not only the analysis band. Counts retain existing ADC rail diagnostics. Spectrum is authoritative; a crash between writes may leave missing ADC metadata. No extrapolation where absent.

Session JSON contains actual settings and SHA-256 config_id (canonical sorted compact JSON), acquisition mode and explicit tuner/analysis centers. Config identity includes acquisition version, declared hardware label and antenna; labels are operator-supplied, not measured. Structured session_start/session_end events record session/config/mode; log physical interventions separately in UTC.

Asynchronous callbacks feed a bounded FIFO (32 blocks). Application drops are counted. Coverage is processed samples divided by nominal samples over callback boundary time; neither coverage nor drop counts establish absence of USB losses. UTC timestamps are host callback times. First block and incomplete final interval are discarded. Thermal readings are host temperatures. No automatic RFI rejection.
