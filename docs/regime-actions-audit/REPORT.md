# GitHub Actions automation audit — blocked, not operational

No workflow was created or enabled. No remote resources were provisioned, no state
was uploaded, no live observation was triggered, and no deployment/commit/push was
performed. Implementation stopped before Phase 3 under the user's explicit Phase 2
stop condition. The files below are read-only audit tooling and evidence, not an
automation implementation.

## 1. Created and modified files

Created:

- `scripts/audit_regime_actions.py`: read-only, fail-closed preflight; exits 2 to
  indicate the current frozen experiment is not automation-ready.
- `ai-service/tests/automation/test_regime_actions_audit.py`: eleven audit checks.
- `docs/regime-actions-audit/REPORT.md`: this report.
- `docs/regime-actions-audit/evidence.json`: frozen hashes, protected-file check,
  complete existing-state hash inventory and identified portability/durability gaps.
- `docs/regime-actions-audit/state_integrity_after.json`: state comparison after work.
- `docs/regime-actions-audit/tests.txt`: final complete-suite output.

Modified pre-existing files: **none**. The pre-existing changes to
`ai-service/requirements-live.txt` and `ai-service/results/live_eval_latest.json`
remain untouched. The prior regime package, tests and artifacts were already
untracked; this task did not stage or commit them. Existing workflows are untouched.
No secrets/keys/credentials or raw private data were added.

## 2. Frozen identity and integrity

All checks in `evidence.json` pass:

| Item | Verified value |
|---|---|
| Selected candidate | core_hmm_5 |
| Actual artifact version | 129529e9b41acd8a |
| Model file SHA-256 | 8d19780c541fd3f4582d13df3b362946a9290c9924b252f0f5a0f66c1accc719 |
| Protocol canonical SHA-256 | ccd1cc6a0dc0d41c4accfc6a0255b4678af615ca0b7c133704d4d1744f97960c |
| Feature configuration SHA-256 | ab85b9e18c646e809c32e1081837c8b366603ca9eebe16b9b605f4991850418f |

The protocol hash specified in the request is the existing canonical JSON content
digest excluding `protocol_hash`, not a raw-file digest. Its unchanged raw-file
SHA-256 is `8398236ecde137b527f7b40ddc9a9a41b2acfc56342d1061aa42ffb4a8e056ef`.
The audit verifies both meanings explicitly; it does not change expected values.
The feature hash is independently recomputed from columns, frozen model config,
scaler parameters and exact `features.py` bytes, not merely trusted as a JSON field.

All **1,035 protected baseline files** match, including the original 248-file
HAR-LAD/repository protection snapshot. Frozen source hashes match. Every file in
the existing prospective state inventory remains unchanged, with no new state
files. Prospective observations remain at zero. Only synthetic test directories
under the already isolated `test_tmp` root were used by tests.

## 3. Exact existing execution behavior

`once` obtains a per-root operating-system lock, writes an attempt-start event,
checks the frozen protocol/model/source/runtime, reconstructs missing reports,
validates existing predictions, then checks completion, duplicates and eligibility.
An eligible attempt retrieves actual daily/hourly Binance data, writes snapshots
and source-quality evidence, filters causally, checks the final execution deadline,
validates the record, atomically publishes the dated prediction, appends an
attempt-result event, and generates derived reports. It never backfills dates.
Error statuses end in `_error` and the CLI exits nonzero. `not_due`, `duplicate`
and `complete` are successful no-inference outcomes. Report errors are logged and
can be repaired on a later invocation; they do not roll back a published record.

`monitor` repeatedly calls `once`, sleeps until the next slot or retry, and stops
on Ctrl+C, completion or compatibility error. It is unsuitable for a scheduled
ephemeral Actions job and was never invoked in this task.

`status` is **not read-only**: it verifies and calls `refresh`, potentially creating
daily, weekly, stability, reliability and final reports. It must also be included
in any persistence transaction. This task did not invoke it on production state.

State lives under `ai-service/regime_detection_artifacts/prospective_30d/`, including
config/protocol.json, predictions, commissioning, raw data-quality snapshots,
monitoring events, reports and checkpoints. Only that production root and test_tmp
are writable through the existing storage guard. A configurable `--root` does not
authorize arbitrary external locations. Lock filenames are not remote leases;
the actual byte/flock lock exists only within one filesystem/kernel environment.

Publication fsyncs a temporary file, then uses non-replacing rename on Windows or
hard-link creation on POSIX. Existing destinations are not overwritten. The lock
is automatically released on process death. A restart on the **same surviving
filesystem** can recover a prediction whose derived reports were not yet written.
These are local atomicity/recovery properties, not cross-runner durability.

## 4. Runtime and data prerequisites

The protocol pins these installed distribution versions exactly:

- numpy 2.5.4
- pandas 3.0.6
- scipy 1.18.1
- scikit-learn 1.9.1
- requests 2.34.2
- threadpoolctl 3.7.0

The validated local interpreter is Python 3.13.15. The package also uses standard
library modules, Windows `msvcrt` or POSIX `fcntl`, and the transitive dependencies
of the distributions above. No requirements or environments were changed. Existing
HAR-LAD live/serving requirements are not a sufficient regime runtime and must not
be edited or reused as an implicit new dependency contract. Linux wheel availability
and numerical parity have not been established in this task.

Runtime requires the frozen regime source tree; historical_v2 selected_model.json,
summary.json and core_hmm_5/test/{model,metrics}.json; protocol and the complete
current prospective state; and public Binance access. Historical reproduction/init
also needs the raw hourly CSV and historical test timeline. Automation must restore
the existing protocol and must **never call init to replace missing remote state**.
Ignored historical data and currently untracked sources/artifacts are not supplied
by a normal remote checkout until a separately reviewed packaging step occurs.
Packaging must preserve exact bytes (including line endings), because source and
model verification hashes raw file bytes.

## 5. Blocker: Ubuntu/Linux verification

Seven keys in the registered source manifest contain literal backslashes, for
example `prospective\\protocol.py`. Frozen `protocol.verify` joins them directly
with `SOURCE / name`. On Windows these are directory separators. On POSIX they are
literal characters in a single filename, not the existing `prospective/protocol.py`.
A standard Ubuntu checkout therefore fails verification before inference.

The audit tests demonstrate this using Python's PurePosixPath semantics against the
actual file inventory. **No native Ubuntu execution test is claimed:** WSL reports
that it is not installed, and Docker is unavailable. No platform software was
installed or existing infrastructure modified to obtain a test environment.

Normalizing stored paths changes the frozen protocol digest. Normalizing inside
the existing verifier changes a source hash pinned by that protocol. No such edit
was made. Filename aliases, monkeypatching and disabling hash checks were not used
as unvalidated compatibility workarounds. A Windows runner could avoid this specific
path issue while preserving the protocol, but does not solve the durability issue.

## 6. Persistence design and why ordinary upload is insufficient

GitHub-hosted jobs normally receive fresh runner instances; local files do not form
a cross-job database. See [GitHub runner documentation](https://docs.github.com/en/actions/how-tos/write-workflows/choose-where-workflows-run/choose-the-runner-for-a-job).

An ordinary `restore -> once -> upload artifact/push state commit` design has this
unprotected interval:

1. The frozen runner atomically publishes a legitimate prediction locally.
2. The host disappears before the remote upload/commit is acknowledged.
3. The next runner restores the previous remote state, which lacks that prediction.

An `always()` upload step, `cancel-in-progress: false`, remote commit CAS, or a
longer timeout cannot make that later step execute after host loss. Artifacts/caches
cannot close this interval. The workflow cannot regenerate the lost original
observation after its window without violating the no-backfill rule. A snapshot
strategy can preserve **previously remote-committed** records, but that is weaker
than the requested preservation of all published observations.

No authoritative remote persistence mechanism has therefore been implemented or
claimed reliable. A dedicated state branch with atomic ref advancement, immutable
objects/manifests, expected-parent checks and no empty fallback is a reasonable
candidate only if the user explicitly accepts the different durable-commit boundary.
It does not by itself satisfy the current strict requirement.

Keeping the current semantics requires separately validated durable filesystem
storage at the time the existing publication returns, with compatible locking,
rename/link and fsync behavior, or dedicated persistent execution infrastructure.
No such resource is configured or proven here, and provisioning infrastructure is
outside this task's no-deployment scope. Using a generic object-store mount without
testing these semantics would merely move the unverified assumption.

An explicit initial seed must include the complete current state and a pinned
manifest. Missing/corrupted state must stop the job, never initialize an empty run.
Concurrent state writers require both orchestration control and a durable commit
or lock protocol. Corrupt-state restoration, interrupted-job recovery and actual
cross-runner persistence end-to-end tests remain unimplemented/unverified.

## 7. Schedule and deadline findings

The requested UTC trigger set would be:

```text
10-59/5 0 * * *
*/5 1 * * *
0 2 * * *
```

This expresses 23 requested attempts from 00:10 through 02:00. It is documented
only; no scheduled workflow file exists. GitHub may delay or drop scheduled jobs,
so invocation time must be passed through the existing clock/eligibility checks,
never substituted with the nominal cron time. See [GitHub scheduling limitations](https://docs.github.com/en/actions/how-tos/troubleshoot-workflows).

The frozen deadline is **02:00:00 UTC**, and publication validates execution time.
Even an invocation beginning exactly at 02:00 cannot finish network retrieval and
inference by that same instant. The final requested trigger can be a no-op/failure,
but cannot be promised a successful final inference under the unchanged protocol.
The 01:55 slot is the last scheduled opportunity with positive execution time.
No grace period, backdating or deadline change was introduced.

## 8. Tests and limits of evidence

- Original complete AI Service suite: **56 passed, 1 existing deprecation warning
  in 20.46 seconds**.
- New audit-only tests: **11 passed in 0.10 seconds**. They verify frozen hashes,
  deliberate model/protocol/feature mismatch rejection, POSIX path incompatibility,
  exact frozen retry boundary expression and raw/canonical protocol-hash distinction.
- Final complete suite including the audit checks: **67 passed, 1 existing
  deprecation warning in 20.72 seconds**. Exact output is in `tests.txt`.

The existing prospective tests already exercise local synthetic success,
duplicates, recovery, corruption and completion. Neither those tests nor the new
preflight checks prove cross-GitHub-runner persistence. No controlled remote
end-to-end run, native Ubuntu compatibility run, restoration/store concurrency
test or real prospective inference was performed. No operational claim is made.

## 9. Permissions, configuration and enabling

There are **no safe enablement commands for the current blocked design**. Do not
enable a production schedule or dispatch a live attempt based on this audit.

Before a workflow can be implemented and enabled:

1. Approve a compatible execution/durability design: for example dedicated persistent
   Windows execution/storage with verified publication semantics, or an explicitly
   reviewed change to the frozen portability/durable-commit contract. This task
   authorizes neither protocol changes nor deployment of new infrastructure.
2. Provision/identify only the dedicated storage and necessary least-privilege
   credentials/identity through a separately authorized step. Permission requirements
   depend on that choice; no broad repository-write token was created here.
3. Review and package the exact existing untracked source, historical artifacts and
   complete state without secrets, private paths/log metadata or line-ending drift.
   Pin the initial state manifest and refuse missing/corrupt restore.
4. Implement one default-branch-only, concurrency-controlled workflow with full-SHA
   pinned actions, explicit timeouts, `cancel-in-progress: false`, status/audit logs
   and a disabled-by-default execution gate. It must call `once`, never `monitor`.
5. Verify restoration, immutable append, integrity before/after, interruption at
   publication boundaries, corruption and concurrent writers on the actual target
   platform/store using isolated synthetic test state.
6. Review the controlled end-to-end results. Only after explicit authorization,
   seed the production store once and enable the schedule/manual live dispatch.

The stop is required by the user's Phase 2 instruction: “STOP and report the blocker
instead of improvising.” No user changes or frozen experiment state were sacrificed
to make an automation skeleton appear complete.
