"""Run PIX-014 measured inquiry-economics experiment."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.pixel_multifield.inquiry_economics.economics import run_experiment


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--samples", type=int, default=9)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()
    result = run_experiment(samples=args.samples)
    rendered = json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n"
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    print(json.dumps({
        "schema": result["schema"],
        "result_digest": result["result_digest"],
        "acceptance": result["acceptance"],
        "measured_costs_ns": result["measured_costs"]["costs_ns"],
        "selected_direction_capture": result["selected_direction_capture"],
        "artifact": str(args.output) if args.output is not None else None,
    }, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
