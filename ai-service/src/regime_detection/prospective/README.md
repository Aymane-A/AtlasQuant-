# Frozen-model prospective validation

This is an independent observation runner, not a new model. It imports the existing
causal feature/inference functions without changing them. No training, trade, service,
dependency installation, system-wide scheduling or HAR-LAD interaction is performed.
The only writable production root is `regime_detection_artifacts/prospective_30d`.
Tests can additionally write inside `regime_detection_artifacts/test_tmp`.

## Registered protocol and counting

`init` verifies the original model's content-derived version `129529e9b41acd8a`,
five states, convergence, core features, scaler/configuration, selection in
historical_v2, equality with its evaluated artifact, and reproduces the 420-day
historical holdout. This reproduction is a compatibility test, never a prospective
observation. historical_v1 cannot be selected. Model, inference/monitor source,
feature-configuration and dependency-version hashes are pinned in protocol.json.
Every attempt rechecks them; mismatches fail closed. No automatic replacement/refit.

Registration sets the first prospective date to the next UTC day. The daily
observation is the market candle available at **00:00 UTC**. Inference is scheduled
at **00:10 UTC**, with retries every five minutes through **02:00 UTC**. The actual
retrieval/execution times are recorded, never rewritten to the scheduled time.
Inference finishing after the deadline does not publish a prediction. The latest
completed daily candle must match the observation date exactly.

The initial nominal period is 30 calendar dates. Completion requires 30 distinct
valid observations, so missing days extend observation beyond the nominal period.
All missed dates remain missing; later restarts cannot backfill them. The current
open observation window is pending, not yet missing. Coverage denominator includes
all due dates through the thirtieth valid observation. Commissioning observations
are stored separately and never count. Historical and synthetic test data never
enter prospective statistics.

## PowerShell commands

Use the existing research Python executable; no installations or environment edits.
Run from a normal terminal with Internet access. Settings below affect this process
only, not HAR-LAD's runner or environment.

```powershell
Set-Location C:/AtlasQuant-/ai-service
$env:OPENBLAS_NUM_THREADS='1'
$env:OMP_NUM_THREADS='1'
$env:PYTHONDONTWRITEBYTECODE='1'
# Register once; repeated init verifies the existing protocol without resetting it.
.venv/Scripts/python.exe -B -m src.regime_detection.prospective init
# Mode A: one scheduled attempt; outside the window returns not_due, never backfills.
.venv/Scripts/python.exe -B -m src.regime_detection.prospective once
# Read/rebuild derived reports and show cumulative status.
.venv/Scripts/python.exe -B -m src.regime_detection.prospective status
# Mode B: foreground monitoring. Keep this terminal and computer running.
.venv/Scripts/python.exe -B -m src.regime_detection.prospective monitor
```

**Ctrl+C** gracefully stops this foreground monitor. Restart with the same command
and root; it loads existing records, checks hashes, regenerates any missing reports
and resumes the next eligible slot. It does not restart HAR-LAD. No Windows Task
Scheduler, GitHub workflow, service, automation or background process is created.
Background launch requires explicit user confirmation. Host sleep/shutdown means
unobserved slots; the program cannot claim availability while it is not running.

Optional commissioning and source inspection (not counted days):

```powershell
.venv/Scripts/python.exe -B -m src.regime_detection.prospective commission
.venv/Scripts/python.exe -B -m src.regime_detection.prospective source-check
.venv/Scripts/python.exe -B -m src.regime_detection.prospective replay --record C:/AtlasQuant-/ai-service/regime_detection_artifacts/prospective_30d/predictions/YYYY-MM-DD.json
```

`replay` recomputes the prediction from its exact saved API snapshot without a new
network request, count, prediction or retrospective smoothing. It also accepts a
commissioning record. Historical post-training prices are used solely as causal
filter context, never as a source of evaluation labels or new observation counts.
The monitor does not read held-out timelines to generate incoming predictions.

## Data quality and source consistency

The model always consumes direct Binance BTCUSDT UTC daily OHLCV. Each attempt
independently fetches the latest 48 closed hourly candles to cross-check daily OHLCV
aggregation. Hourly candles never substitute for missing daily input. Missing,
duplicate, nonfinite, inconsistent or unaligned inputs fail validation. The latest
day must have 24 valid hourly observations and compatible OHLCV to publish.

Frozen parity tolerances: relative 1e-7 for all fields; absolute 1e-7 for prices and
1e-5 for base volume. All absolute/relative differences and missing timestamps are
recorded. Failures are logged rather than silently changing sources. `source-check`
separately compares the final seven historical days in the untouched raw hourly
dataset with independently downloaded daily bars. These samples remain explicitly
historical. This is limited sampling, not proof of parity on all dates.

Raw daily/hourly API payloads, endpoint and retrieval-start/end UTC timestamps are
saved per successful fetch. The prediction includes a snapshot hash, exact raw
feature values, feature/config hash, model version/hash, selected state, semantic
and state probabilities, entropy, confidence, daily log return, 7-day daily-return
volatility, hourly-return realized volatility, momentum, drawdown, trend, freshness,
inference latency and warnings. API errors are logged even without a snapshot.

1000 daily candles must cover the full post-training filter replay plus feature
lookback. When that eventually becomes insufficient, fail closed; do not silently
reset the posterior, retrain, or alter parameters. Market-provider historical
revisions may affect a new replay; the exact snapshot preserves reproducibility
of each originally published prediction.

## Persistence and recovery

The operating-system byte/file lock prevents concurrent writers and is released
on process exit; a stale lock filename is harmless. Files are fsynced before atomic
no-overwrite publication (Windows rename; POSIX hard link). A crash before publication
may leave an ignored `.pending-*` file; it never counts. Predictions use one filename
per UTC date. Checksums, chronology, source compatibility, probability normalization,
semantic mapping and snapshot integrity are verified before records count.

If a crash occurs after a prediction but before its daily report, the next invocation
reconstructs the report without downloading or generating a second prediction.
Unreadable/corrupt predictions remain uncounted and block normal reporting rather
than being overwritten. Do not delete or rewrite a production prediction to force a
pass; document the incident and investigate separately.

Directories: config, predictions, commissioning, daily_reports, monitoring_logs,
data_quality/snapshots, stability, reliability, checkpoints, weekly_reports,
final_report. Monitoring logs are immutable events, including start/result pairs.
Unfinished attempts older than ten minutes are reported as interrupted; more recent
ones are pending. Foreground sessions log elapsed time on graceful exit; system
uptime is deliberately null because process runtime is not observation coverage.

## Reports and scientific interpretation

Daily reports include the exact previous UTC day's regime; gaps are never bridged
as one-day transitions. State and semantic transition counts use adjacent dates.
Unobserved transition rows have no evidence (zero entries plus an explicit flag),
not an estimated zero probability. Runs break at gaps and boundary runs are censored.
Weekly reports occur at 7, 14, 21 and 28 completed days, even if calendar gaps exist.
The final report is emitted only at 30 valid days. Interim status is never called
completion merely because a process was started or 30 calendar days passed.

Diagnostics include regime shares, state persistence, class consistency, confidence
and entropy distributions, mean probability vectors, rolling last-seven-observation
confidence, contemporaneous per-regime return/volatility/momentum/drawdown/trend
distributions, directional-return fractions, weak-trend fractions, and relative
volatility compared with other prospectively observed regimes. Historical holdout
comparisons are shown in a separate sample with no pooling.

Frozen descriptive warnings: absolute confidence jump >0.25; more than half of
adjacent labels switching in seven observations; same label for seven consecutive
days; Unknown >25% in seven observations; no Sideways after seven observations;
confidence >=0.9 with |daily return| >2 times rolling volatility; confidence <0.6
with |daily return| <0.5 times rolling volatility. These are review flags, not model
retuning triggers or trading decisions. A missing Sideways label is reported honestly.

Model posterior is **not calibrated semantic accuracy**. Brier scores and calibration
curves are null without defensible independent reference labels. Contemporaneous
associations are not forecasts. Thirty days, one asset and dependent observations
cannot establish trading profitability, robust calibration or generalization.
Further observation and independently labeled evaluation are the appropriate next
research phase; do not redefine labels to make these reports look better.

## Tests

Dedicated tests are in `tests/regime_detection/test_prospective.py`. Synthetic
30-day sequences test the completion gate only in an isolated temporary root.
All existing AI Service tests must also pass. The original HAR-LAD protection
baseline and the new 1035-file frozen baseline are compared at engineering handoff.
No protected files are modified to resolve test-environment problems.
