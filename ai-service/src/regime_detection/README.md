# Independent Market Regime Detection

Experimental information only. No trades, portfolio changes, risk-setting changes,
backend routes, imports from HAR-LAD, or changes to shared dependencies/schedulers.
All writes are restricted to `ai-service/regime_detection_artifacts`. Existing
experiment files cannot be overwritten. Raw historical data is read-only.

## Run (PowerShell)

```powershell
Set-Location C:/AtlasQuant-/ai-service
$env:OPENBLAS_NUM_THREADS='1'
$env:OMP_NUM_THREADS='1'
.venv/Scripts/python.exe -B -m src.regime_detection experiment --run my_new_run
.venv/Scripts/python.exe -B -m src.regime_detection shadow --model C:/AtlasQuant-/ai-service/regime_detection_artifacts/historical_v2/selected_model.json --run my_shadow
# Optional foreground loop; Ctrl+C stops only this process.
.venv/Scripts/python.exe -B -m src.regime_detection shadow --model C:/AtlasQuant-/ai-service/regime_detection_artifacts/historical_v2/selected_model.json --run my_shadow --loop --interval 3600
```

No dependency installation is needed in the existing research environment. Uses
numpy, pandas, scipy, sklearn, threadpoolctl and requests already installed. Nothing
is installed into the serving/live runtime. Experiments limit numerical thread pools
to one. This implementation uses daily cadence, not hourly regime classification.
The optional monitor is not installed as a service or scheduled automatically.

## Components

`config.py`: independent paths, feature lists, immutable defaults, output confinement.
`data.py`: strict OHLCV validation and complete closed daily aggregation.
`features.py`: causal features, training-only winsorization and standardization.
`models.py`: diagonal Gaussian HMM, K-Means soft assignments, two-sided CUSUM.
`training.py`: independent artifact creation, model version and causal inference.
`labeling.py`: training state profiles, labels and aggregated regime probabilities.
`evaluation.py`: chronological splits, expanding folds, diagnostics and state alignment.
`experiment.py`: experiment orchestration and candidate comparisons.
`reporting.py`: exclusive-create JSON/CSV writers.
`live.py`: independent Binance daily fetch and post-training causal replay.
`shadow.py`: validation gate, immutable daily predictions, independent run logs.

## Data and features

Historical source: Binance BTCUSDT hourly raw file, 2020-01-01 through 2026-09-30.
Duplicates, descending/unaligned timestamps, infinities, nonpositive prices,
negative volume and invalid OHLC geometry are rejected. NaNs and zero volume mark
the whole candle invalid. Missing hours are exposed on an hourly grid, never filled.
A daily bar needs 24 valid hours. Invalid days remain NaN. Features require complete
windows; missing days invalidate all affected windows. No forward/backward filling.
Daily index is the next midnight UTC: the moment that candle is available.

| Feature | Calculation at closed day t |
|---|---|
| return | log(close_t / close_t-1) |
| volatility | sample standard deviation of last 7 daily log returns |
| momentum | sum of last 7 daily log returns |
| trend | 7-day return sum / 7-day absolute-return sum; zero denominator missing |
| range | 7-day mean of (high-low)/close |
| volume_change | log(volume_t / volume_t-1) |
| drawdown | close / maximum close in last 28 days minus 1 |
| mean_return | mean of last 28 daily log returns |

Core features are the first four. Full features use all eight; both use the same
complete-case rows for fair time-period comparisons. Per-feature 1st/99th percentile
clipping bounds, mean and standard deviation are fitted on training rows only.
Outliers remain in the raw data and descriptive profiles. Clipping can suppress
novel crisis magnitudes; it is not evidence that extreme observations are errors.

## Algorithms and inference

HMM: 2/3/4/5 latent states, diagonal Gaussian emissions, K-Means initialization
(five initializations, fixed seed), scaled forward/backward Baum-Welch, variance
floor 0.02 in standardized units, 60 EM iterations, per-observation likelihood
change tolerance 0.0001. Transition pseudocount 0.001 prevents zero probabilities.
Convergence and likelihood history are saved. This is a small independently tested
implementation, not hmmlearn. Training smoothing is internal to fitting on training
data only; every exported timeline uses forward filtering. No retrospective
smoothed predictions are exported or claimed as real-time predictions.

Sequence state resets across missing daily observations. The first adjacent
out-of-sample day starts from the training terminal posterior. K-Means baseline
uses spherical shared residual variance and uniform priors to turn distances into
normalized, **uncalibrated** soft assignment weights. HMM posterior probabilities
are also model-dependent and not calibrated probabilities of economic truth.
CUSUM standardizes daily returns with training mean/std, allowance 0.5 and threshold
5; it emits change alarms rather than invented regime probabilities. CUSUM resets
at each evaluation period and after alarms; it counts retained observations across
gaps. Its output is separate from regime classification.

## State labeling

Use causal training assignments to profile each state. Require at least 30 assigned
days. Compute a Newey-West-style 7-lag HAC interval on the state-conditioned return
mean, retaining zeros outside that state in the training sequence. A state is high
volatility if its average 7-day volatility exceeds the training 75th percentile.
Otherwise a positive/negative return interval together with positive/negative
momentum and trend identifies bull/bear. An interval crossing zero with absolute
mean trend below 0.2 identifies sideways. Anything else is Unknown. High volatility
takes precedence over direction. This mapping is descriptive and post-selection;
the HAC interval is not a formal discovery test or proof of regime correctness.

State IDs may permute, multiple states may share a label, and not all four labels
must occur. Sum state probabilities by semantic label; abstain on the hard label
when maximum semantic probability is below 0.6. Probabilities are left unchanged
when abstaining, so an Unknown hard decision need not have the largest Unknown
probability. Confidence is the maximum semantic probability, not proven accuracy.

## Validation

60%/20%/20% chronological rows, no shuffle. Four expanding folds evaluate 40–50%,
50–60%, 60–70%, 70–80%; the final 20% is excluded. The latter two folds overlap
the standalone validation window and are **not independent additional evidence**.
Each model/scaler/label map is refitted on its fold training data. No future targets
are fitted, so no forward-target embargo is needed. Lookback overlap across a split
uses observations already available at prediction time and is intentional.

Select only among converged core HMM candidates by validation predictive log density.
Full-feature sensitivity is reported separately: likelihoods across different
dimensions are not comparable. Freeze selection before scoring final holdout. Refit
each candidate once on train+validation and report all holdout results, never use
holdout rankings for selection. The selected artifact remains that pre-test fit;
shadow monitoring never retrains. One seed is used; initialization robustness has
not been established. Overlapping features violate diagonal independence assumptions.

Artifacts include configuration, data hash, library versions, splits, models/versions,
training profiles/history, per-day semantic and state probabilities, transitions,
regime distributions, feature profiles, duration statistics, CUSUM alarms and summary.
Transition frequencies count adjacent valid days only; unobserved rows are zero,
not an estimated probability distribution. Duration runs break at missing days;
boundary runs are censored. Persistence is observed same-state frequency, consistency
is observed same-label frequency. State stability uses optimal state-ID matching
on a fixed 100-day past anchor; it is descriptive, not out-of-sample accuracy.
Detection delay is explicitly null because no independent onset labels exist.
No clustering score is presented as market accuracy or a trading advantage.

## Shadow behavior

Requires selected_model.json beside a completed experiment summary and exactly
matching its selected candidate test artifact, with converged fit. Fetches up to
1000 closed UTC daily BTCUSDT candles directly from the Binance public data API,
independently of HAR-LAD stores. Replays all post-training feature days from the
training posterior, so repeated invocations are deterministic for unchanged data.
Missing latest features, stale candles, insufficient post-training coverage or
network errors produce an error log and no prediction. If the frozen model ages
beyond available replay coverage, monitoring fails closed; no silent retraining.
Daily API bars and aggregated hourly historical bars can differ; this is a data
source consistency limitation requiring continued observation.

Predictions are exclusive-create files keyed by UTC day and model version. Repeated
polls do not overwrite them. A separate JSON log records every attempt. There is no
trading client, API integration, scheduler registration, order capability or write
to existing data/models/results. Stop with Ctrl+C. An interrupted write could leave
an incomplete new artifact; inspect/restart into a new run directory, never modify
HAR-LAD to recover this module.

## Tests

From repository root (use a fresh basetemp directory inside the output root):

```powershell
$env:TEMP='C:/AtlasQuant-/ai-service/regime_detection_artifacts/test_tmp'
$env:TMP=$env:TEMP
ai-service/.venv/Scripts/python.exe -B -m pytest ai-service/tests/regime_detection -q -p no:cacheprovider --basetemp=C:/AtlasQuant-/ai-service/regime_detection_artifacts/test_tmp/manual
```

Tests cover feature arithmetic/prefix invariance, missing/invalid candles, scaling,
chronological splits, exact-enumeration HMM likelihood, continuation, gaps, timestamp
units, labeling permutation/abstention, normalization, transitions, persistence,
shadow idempotency/failure/staleness/artifact validation, write confinement and baseline
hashes. Synthetic data is used only for tests, never as historical experiment input.
The hash test intentionally compares this task's protection snapshot; if the original
project later legitimately changes, create a new reviewed audit baseline.
