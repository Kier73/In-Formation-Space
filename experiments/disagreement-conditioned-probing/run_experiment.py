from __future__ import annotations

import argparse
import json
from pathlib import Path

from experiment import build_report, validate_report
from audit_report import audit_report


def main() -> None:
    parser = argparse.ArgumentParser(description="Run DCP-001 exact finite experiment")
    parser.add_argument("--target-bit", type=int, choices=(1, 2), default=1)
    parser.add_argument("--output", type=Path, default=Path("results.json"))
    args = parser.parse_args()
    report = build_report(target_bit=args.target_bit)
    validate_report(report)
    audit_report(report)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({
        "output": str(args.output),
        "digest": report["content_digest"],
        "baseline_value": report["baseline"]["task_value"],
        "selection": report["selection"],
    }, sort_keys=True))


if __name__ == "__main__":
    main()
