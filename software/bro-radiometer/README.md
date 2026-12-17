# BRO Radiometer 1.0

Continuous relative-power observations at 49.550 MHz. Ubuntu, RTL-SDR Blog V4, NumPy and pyrtlsdr. No audio, no raw IQ storage, no absolute calibration.

## Install

```sh
sudo apt install python3-venv python3-numpy
python3 -m venv --system-site-packages ~/.venvs/bro
~/.venvs/bro/bin/pip install pyrtlsdr
```

Use a V4-compatible librtlsdr driver (the existing working V4 driver should be retained). Close SDR++ before starting. Do not transmit into or near the connected receive antenna without appropriate protection.

```sh
~/.venvs/bro/bin/python -m unittest -v
~/.venvs/bro/bin/python monitor.py
```

Stop with Ctrl+C. The program retries receiver errors. It does not detect every USB sample loss; coverage is a wall-clock throughput diagnostic, not proof of continuity. A hardware test on H20 is required before unattended deployment.

## Data

Default root: `~/BRO/monitoring`. Daily UTC CSV files are appended and flushed per row. Rows are assigned to the UTC date of their start; a row can straddle midnight. Session JSON records settings and frequency grid. Spectrum contains 299 bins (49.400–49.699 MHz, excluding DC at 49.550 MHz), mean and population standard deviation of linear window-normalized relative bin power. Hann equivalent noise bandwidth is approximately 1.5 kHz; bin spacing is 1 kHz. FFTs are nonoverlapping. No dBm or kelvin calibration. ADC rail count refers to individual I/Q components, not complex samples. Coverage may exceed one briefly because of USB buffering. UTC timestamps are host acquisition boundaries, not hardware timestamps. Thermal readings are host sensors, not SDR temperature. `events.csv` is reserved for manual annotations. Receiver errors are logged separately. Partial intervals on normal shutdown are retained if samples are available; a failed read can discard the current interval. No automatic RFI rejection is applied.

## Optional unattended operation

Copy `monitor.py` to `~/BRO/scripts/monitor.py` and `bro.service` to `~/.config/systemd/user/bro.service`. Then:

```sh
systemctl --user daemon-reload
systemctl --user enable --now bro.service
sudo loginctl enable-linger "$USER"
```

Disable automatic suspend in Ubuntu. Stop with `systemctl --user stop bro.service`. Inspect with `journalctl --user -u bro.service -n 30`. Do not run a second instance manually. Monitor disk space; expect roughly 80–90 MB/day for mean and standard deviation at full precision. No automatic deletion.
