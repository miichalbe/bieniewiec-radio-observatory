# BRO Radiometer 1.1

Relative spectral power in 49.400–49.700 MHz (upper edge exclusive), 300 bins at 1 kHz spacing. RTL-SDR Blog V4, tuner 49.850 MHz, 2.048 MS/s, 20.7 dB gain, 2048-point Hann FFT, 10 s nominal integration (typically 10.24 s). No absolute calibration.

## Run

Use the V4-compatible driver and Python environment with NumPy and pyrtlsdr. Close SDR++ and any previous monitor instance.

```sh
~/.venvs/bro/bin/python -m unittest -v
~/.venvs/bro/bin/python monitor.py --data-dir ~/BRO/monitoring-v11-test
```

Stop with Ctrl+C. For production, omit --data-dir (default ~/BRO/monitoring). Do not mix v1.0 and v1.1 CSV schemas.

Install bro.service in ~/.config/systemd/user/ with monitor.py at ~/BRO/software/bro-radiometer/monitor.py. Enable user lingering and disable system suspend.

```sh
systemctl --user daemon-reload
systemctl --user enable --now bro.service
```

## Data

Daily UTC CSV files, session JSON, receiver log. 911 spectrum columns: 11 metadata fields and 300 values each for mean, population standard deviation and maximum linear relative power. Hann ENBW approximately 1.5 kHz. No audio or raw IQ storage.

Asynchronous callbacks feed a bounded FIFO (32 blocks). Application drops are counted. Coverage is processed samples divided by nominal samples over callback boundary time; neither coverage nor drop counts establish absence of USB losses. UTC timestamps are host callback times. First block and incomplete final interval are discarded. Thermal readings are host temperatures. No automatic RFI rejection.

The session JSON `center_hz` denotes the tuner center (49.850 MHz), not the nominal analysis center (49.550 MHz). The intentional 300 kHz offset keeps DC outside the analysis band. Bin centers are 49.400–49.699 MHz inclusive (300 bins). See [analysis metadata](../../analysis/metadata.json).
