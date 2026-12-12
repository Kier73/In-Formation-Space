"""Run PIX-013 task-relative intervention-aware visual inquiry."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.pixel_multifield.task_relative_inquiry.inquiry import run_experiment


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
        "case_summary": {
            key: {
                "status": value["status"],
                "host_runs": len(value["host_runs"]),
                "first_probe": (
                    value["frontier"][0]["policy"]["probe_id"]
                    if value["frontier"] else None
                ),
            }
            for key, value in result["cases"].items()
        },
        "artifact": str(args.output) if args.output is not None else None,
    }, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
