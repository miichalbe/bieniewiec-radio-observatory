# Receivers and acquisition

## Active setup — 15 December 2026

- Receiver: RTL-SDR Blog V4 (RTL2832U / Rafael Micro R828D).
- Host: H20 computer, Ubuntu 26.04.1 LTS.
- Interactive software: SDR++ v1.3.2, build dated 18 November 2026.
- Automated logging: `rtl_power` from the installed RTL-SDR tools.

USB detection and tuner identification were confirmed with `lsusb` and `rtl_test -t`. The latter detected the Blog V4 and R828D; its E4000-specific test was not applicable. HF reception was subsequently verified in SDR++ by observing broadcast signals around 7.415 MHz.

## SDR++ configuration used in BRO-001

| Setting | Value |
|---|---|
| Centre frequency | 20.100 MHz |
| Sample rate | 2.4 MS/s |
| Tuner gain | 20.7 dB |
| RTL AGC / tuner AGC | Off |
| Direct sampling | Disabled |
| Bias tee | Off |
| Offset tuning | Off |
| IQ correction | On |
| PPM correction | 0 (not independently measured) |
| Audio mode / bandwidth | USB / 3 kHz |

The audio filter does not define the bandwidth of the displayed RF spectrum.

## Other available equipment

- Yaesu FT-450D HF transceiver and SCU-17 USB interface: available, not used in the experiments recorded here.
- Diamond X-200 on a roughly 6 m mast: not used; the condition of the antenna/feed line is uncertain.

No simultaneous transmission is permitted from the nearby transceiver during these receive-only experiments.
