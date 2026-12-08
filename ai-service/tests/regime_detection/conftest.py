import hashlib
import json
import subprocess
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[3]

BASELINE = (
    ROOT
    / "ai-service/regime_detection_artifacts/audit/baseline.json"
)

BASELINE_SHA256 = (
    "2c9df62ea14dbc4fbac3428c83f84c712"
    "a27da537cdad71bb4ff31442e9fba88"
)

LIVE_GROWING = {
    "ai-service/data/live/candles.csv",
    "ai-service/data/live/forecasts.csv",
    "ai-service/data/live/run_log.csv",
    "ai-service/results/live_eval_latest.json",
}


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def protected_paths():
    assert BASELINE.is_file(), "Historical manifest missing"
    assert sha256(BASELINE) == BASELINE_SHA256, (
        "Historical manifest modified"
    )

    manifest = json.loads(BASELINE.read_bytes())

    tracked = subprocess.check_output(
        ["git", "ls-files", "-z"],
        cwd=ROOT,
    ).decode("utf-8").split("\0")

    names = set(manifest["sha256"])
    names.update(name for name in tracked if name)
    names.add(BASELINE.relative_to(ROOT).as_posix())

    return sorted(names - LIVE_GROWING)


def snapshot(names):
    result = {}

    for name in names:
        path = ROOT / name

        if path.is_symlink():
            result[name] = ("symlink", str(path.readlink()))
        elif path.is_file():
            result[name] = ("file", sha256(path))
        elif path.exists():
            result[name] = ("other", None)
        else:
            result[name] = ("missing", None)

    return result


@pytest.fixture(scope="module", autouse=True)
def protect_repository():
    names = protected_paths()
    before = snapshot(names)

    yield

    after = snapshot(names)

    changed = [
        name for name in names
        if before[name] != after[name]
    ]

    assert not changed, (
        "Protected repository files modified during tests:\n"
        + "\n".join(changed)
    )
