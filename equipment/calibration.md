# Measurement limitations

The current setup provides relative spectral power measurements only.

- No absolute power, antenna temperature, beam pattern or flux-density calibration has been performed.
- SDR++ display levels and `rtl_power` numerical output use different measurement conventions; do not compare their absolute values directly.
- The antenna-connected/disconnected comparison in [BRO-001](../experiments/BRO-001/) used an open input rather than a documented matched 50-ohm termination.
- Receiver stability, interference, overload and frequency response have not been independently characterised.
- The measured noise includes unknown contributions from the receiver, local electronics, terrestrial propagation, the atmosphere and possibly natural astronomical emission.

Use UTC for new logs; retain the original time zone of older data and document conversions. Keep acquisition settings with each dataset. A spectral anomaly alone is not evidence of astronomical origin.
