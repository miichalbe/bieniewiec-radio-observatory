# Receiver

RTL-SDR Blog V4 (R828D), H20 computer, Ubuntu 26.04.1 LTS.

Initial HF observations used SDR++ and rtl_power. The monitoring configuration is documented in [BRO Radiometer](../software/bro-radiometer/).

17 December 2026: v1.1 passed seven unit tests on H20 (Python 3.14.4, NumPy 2.3.5, pyrtlsdr 0.5.2). A five-minute hardware test confirmed 911 CSV columns, approximately 10.24 s integration, nominal coverage near 100%, and zero application-dropped blocks. This does not establish absence of USB losses or long-term stability.
