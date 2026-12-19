# Equipment

## Antenna

Approximately 17 m of outdoor wire, oriented east–west, approximately 3 m above ground. Earlier records estimated 21 m, including the support cord.

Impedance, gain and radiation pattern have not been measured.

## Receiver

RTL-SDR Blog V4 (R828D), H20 computer, Ubuntu 26.04.1 LTS.

Initial HF observations used SDR++ and rtl_power. The monitoring configuration is documented in [BRO Radiometer](../software/bro-radiometer/).

17 December 2026: v1.1 passed seven unit tests on H20 (Python 3.14.4, NumPy 2.3.5, pyrtlsdr 0.5.2). A five-minute hardware test confirmed 911 CSV columns, approximately 10.24 s integration, nominal coverage near 100%, and zero application-dropped blocks. This does not establish absence of USB losses or long-term stability.

## Measurement limitations

The current setup provides relative spectral power measurements only.

- No absolute power, antenna temperature, beam pattern or flux-density calibration has been performed.
- SDR++ display levels and `rtl_power` numerical output use different measurement conventions; do not compare their absolute values directly.
- The antenna-connected/disconnected comparison in [BRO-001](observations.md#bro-001) used an open input rather than a documented matched 50-ohm termination.
- Receiver stability, interference, overload and frequency response have not been independently characterised.
- The measured noise includes unknown contributions from the receiver, local electronics, terrestrial propagation, the atmosphere and possibly natural astronomical emission.

Use UTC for new logs; retain the original time zone of older data and document conversions. Keep acquisition settings with each dataset. A spectral anomaly alone is not evidence of astronomical origin.
