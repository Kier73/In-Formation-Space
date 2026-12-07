from __future__ import annotations
import argparse
import json
from experiment import build_report, validate_report
from audit_report import audit_report

parser = argparse.ArgumentParser(description="Run DCP-002 and independently audit its exact report.")
parser.add_argument("--output", default="results.json")
args = parser.parse_args()
report = build_report()
validate_report(report)
independent = audit_report(report)
with open(args.output, "w", encoding="utf-8") as f:
    json.dump(report, f, indent=2, sort_keys=True)
    f.write("\n")
print(json.dumps({"output": args.output, "content_digest": report["content_digest"], "independent_audit": independent}, sort_keys=True))

