"""CLI for the deterministic PIX-010 virtual experiment."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.pixel_multifield.predictive_adaptive_language.pix010 import run_experiment


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()
    result = run_experiment()
    encoded = json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n"
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(encoded, encoding="utf-8")
    print(json.dumps({
        "schema": result["schema"],
        "result_digest": result["result_digest"],
        "stable_candidate_classes": result["assertions"]["actual_stable_candidate_classes"],
        "adaptive_dispatches": {
            name: row["trace_tokenization"]["adaptive_dispatches"]
            for name, row in result["profiles"].items()
        },
        "uniform_dense_dispatches": {
            name: row["trace_tokenization"]["uniform_dense_dispatches"]
            for name, row in result["profiles"].items()
        },
        "output": str(args.output) if args.output is not None else None,
    }, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
