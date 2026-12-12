"""Execute the PIX-012 multi-observer action-admission fixture."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.pixel_multifield.multi_observer_admission.admission import run_experiment


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()
    result = run_experiment()
    rendered = json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n"
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    print(json.dumps({
        "schema": result["schema"],
        "result_digest": result["result_digest"],
        "acceptance": result["acceptance"],
        "baseline_successors": [
            action["comparison"]["matches"]
            for action in result["trials"]["baseline"]["actions"]
        ],
        "drift_mismatches": result["trials"]["drift"]["actions"][-1]["comparison"]["mismatches"],
        "artifact": str(args.output) if args.output is not None else None,
    }, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
