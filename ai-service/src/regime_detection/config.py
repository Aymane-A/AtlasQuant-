from dataclasses import dataclass, asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / 'regime_detection_artifacts'
RAW = ROOT / 'data/raw/BTCUSDT_1h_raw.csv'
CORE = ('return', 'volatility', 'momentum', 'trend')
FULL = CORE + ('range', 'volume_change', 'drawdown', 'mean_return')
LABELS = ('Bull Market', 'Bear Market', 'Sideways Market', 'High Volatility Market', 'Unknown')


@dataclass(frozen=True)
class Config:
    seed: int = 42
    iterations: int = 60
    tolerance: float = 1e-4
    variance_floor: float = 0.02
    confidence: float = 0.6
    min_state_days: int = 30
    clip_quantile: float = 0.01

    def dict(self):
        return asdict(self)


def safe_path(path):
    path = Path(path).resolve()
    root = OUTPUT.resolve()
    if not path.is_relative_to(root) or path == root:
        raise ValueError('Writes must be inside regime_detection_artifacts')
    # Resolve existing junctions/symlinks before permitting a write.
    return path
