# Methodology

Continuous monitoring began on 2026-12-17 at 10:17:10 UTC. Keep the acquisition configuration unchanged for at least 72 hours; inspect snapshots without stopping acquisition.

[Analysis metadata](metadata.json) supplements the original session JSON without modifying it.

- Exclude the first 40 minutes of each receiver session from background analysis. Initial power drift is consistent with warm-up but its cause is unconfirmed.
- Mask 49.593–49.595 MHz in background analysis (297 remaining bins). The line at 49.594 MHz coincides with tuner center minus fs/8. A receiver spur is suspected, not confirmed. A future sample-rate test at 1.920 MS/s predicts 49.610 MHz; defer until after the initial monitoring period.
- Retain the weak feature at 49.542 MHz without classification.
- Flag application-dropped blocks and ADC rail counts for review. Preserve all original records and channels.

No astronomical origin has been established.
