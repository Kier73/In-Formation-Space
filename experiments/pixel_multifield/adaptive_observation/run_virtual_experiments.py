"""Run the deterministic PIX-009 adaptive-observation virtual experiments."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.pixel_multifield.adaptive_observation.simulation import (
    run_virtual_experiments,
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--scenarios",
        default="quiet,sparse_motion,occlusion,disagreement,burst",
        help="Comma-separated virtual scenarios",
    )
    parser.add_argument(
        "--reference-only",
        action="store_true",
        help="Do not load optional Structural-Vision or SummerDeltaAttention adapters",
    )
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    scenarios = tuple(item.strip() for item in args.scenarios.split(",") if item.strip())
    if not scenarios:
        parser.error("at least one scenario is required")
    report = run_virtual_experiments(
        scenarios,
        use_cross_repository_adapters=not args.reference_only,
    )
    rendered = json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    print(rendered, end="")


if __name__ == "__main__":
    main()
