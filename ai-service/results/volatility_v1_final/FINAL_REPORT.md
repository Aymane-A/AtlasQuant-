# AtlasQuant - Model 1 Final Validation Report

## Model
- Version: har-lad-v1
- Asset: BTC/USDT
- Forecast horizon: 24 hours
- Evaluation date: 2026-12-08
- Protocol: v1.9.2

## Official Gate 3
- Evaluated duration: 57.6667 days
- Evaluated forecasts: 1385
- Availability: 97.4450%
- Backfill observations: 36
- All four conditions: PASS
- Final verdict: PASS

## Strictly live confirmation
- Evaluated duration: 56.6667 days
- Logged forecasts: 1373
- Evaluated forecasts: 1349
- Backfills: 0
- Availability: 99.1336%
- MAE HAR-LAD: 0.001954940893
- MAE Persistence: 0.002457237864
- MAE HAR-RV: 0.001987632997
- Improvement vs Persistence: 20.4415%
- Improvement vs HAR-RV: 1.6448%
- Range coverage: 85.4707%
- Bias: -17.2771%
- Verdict: PASS

## Statistical uncertainty
- Persistence improvement CI95: [7.08%, 32.73%]
- HAR-RV improvement CI95: [-3.57%, 7.82%]
- Bootstrap block length: 24 rows
- Superiority over HAR-RV is not established.

## Limitations
- Negative volatility forecast bias.
- QLIKE remains worse than HAR-RV.
- Availability measures the logger, not API uptime.
- No demonstrated risk-sizing benefit.
- Full raw-log integrity audit not independently completed.
- Historical protocol deviations remain documented.
- Python dependency security remediation remains pending.

## Final decision
Gate 3 PASS under the existing protocol.

HAR-LAD V1 remains a research information indicator.
No automatic trading or position-sizing authorization.

The model remains frozen.
Continuous monitoring remains active.
Any future refit requires a new model version.
