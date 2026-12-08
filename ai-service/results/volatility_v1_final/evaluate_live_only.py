"""Re-run evaluate_live.evaluate() on LIVE rows only (backfill excluded).

    python src/evaluate_live_only.py

Does not modify evaluate_live.py. Writes results/live_eval_live_only.json
(never touches results/live_eval_latest.json).
"""
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from evaluate_live import evaluate  # noqa: E402

LIVE = ROOT / "data" / "live"
RESULTS = ROOT / "results"


def main() -> None:
    fc = pd.read_csv(LIVE / "forecasts.csv")
    candles = pd.read_csv(LIVE / "candles.csv")

    n_backfill = int((fc["source"] == "backfill").sum())
    live_only = fc[fc["source"] == "live"]
    print(f"excluded {n_backfill} backfill rows, kept {len(live_only)} live rows")

    res = evaluate(live_only, candles)

    print(f"live window: {res['first_as_of'][:16]} to {res['last_as_of'][:16]}")
    print(f"evaluated {res.get('rows_evaluated')} hours over {res.get('span_days', 0):.1f} days")
    print(f"availability (live) = {res['availability_live']:.1%}")
    if "mae_har_lad" in res:
        print(f"MAE  har_lad={res['mae_har_lad']:.6f}  persistence={res['mae_persistence']:.6f}  "
              f"har_rv={res['mae_har_rv']:.6f}")
        print(f"har_lad vs persistence: {res['improvement_vs_persistence']:+.1%}   "
              f"har_lad / har_rv MAE ratio: {res['ratio_vs_har_rv']:.3f}")
        for name in ("persistence", "har_rv"):
            ci = res.get(f"improvement_vs_{name}_ci95_block24h")
            if ci:
                print(f"  improvement_vs_{name}_ci95_block24h: [{ci[0]:+.1%}, {ci[1]:+.1%}]")
        print(f"range_90 coverage = {res['coverage_range_90']:.1%} | bias = {res['bias']:+.1%} | "
              f"QLIKE har_lad={res['qlike_har_lad']:.3f} har_rv={res['qlike_har_rv']:.3f}")
        print(f"share forecast below realized = {res['share_forecast_below_realized']:.1%}")
        for k, v in res["conditions"].items():
            print(f"  condition {k}: {'OK' if v else 'FAIL'}")
        print(f"\n=== {res['verdict']} ===")
    else:
        print(res.get("status"))

    RESULTS.mkdir(exist_ok=True)
    out = RESULTS / "live_eval_live_only.json"
    out.write_text(json.dumps(res, indent=2, default=str), encoding="utf-8")
    print(f"saved {out}")


if __name__ == "__main__":
    main()
