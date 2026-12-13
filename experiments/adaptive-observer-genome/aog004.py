"""AOG-004: adaptive precision with interval-safe task and transition decisions."""
from __future__ import annotations
from dataclasses import asdict, dataclass
import json
from pathlib import Path
from typing import Iterable

DOMAIN_MIN, DOMAIN_MAX = 0, 255
THRESHOLD = 128
PRECISION_TIERS = (1, 2, 4, 8)

@dataclass(frozen=True)
class Interval:
    lo: int
    hi: int
    def __post_init__(self):
        if type(self.lo) is not int or type(self.hi) is not int:
            raise ValueError("interval endpoints must be integers")
        if not DOMAIN_MIN <= self.lo <= self.hi <= DOMAIN_MAX:
            raise ValueError("interval must lie inside the Ground")
    def shift(self, delta: int) -> "Interval":
        if type(delta) is not int:
            raise ValueError("shift must be an integer")
        return Interval(min(DOMAIN_MAX, max(DOMAIN_MIN, self.lo + delta)),
                        min(DOMAIN_MAX, max(DOMAIN_MIN, self.hi + delta)))

@dataclass(frozen=True)
class Observation:
    value: int
    precision_bits: int
    interval: Interval

@dataclass(frozen=True)
class PlanReceipt:
    status: str
    precision_bits: int
    initial_interval: tuple[int, int]
    offsets: tuple[int, ...]
    answers: tuple[bool, ...] | None
    intervals: tuple[tuple[int, int], ...]
    refinements: int
    exact_oracle_answers: tuple[bool, ...]

def validate_value(value: int) -> None:
    if type(value) is not int or not DOMAIN_MIN <= value <= DOMAIN_MAX:
        raise ValueError("Ground value must be an exact integer in [0, 255]")

def observe(value: int, precision_bits: int) -> Observation:
    validate_value(value)
    if type(precision_bits) is not int or precision_bits not in PRECISION_TIERS:
        raise ValueError("precision tier must be one of 1, 2, 4, 8 bits")
    width = 256 // (1 << precision_bits)
    lo = (value // width) * width
    return Observation(value, precision_bits, Interval(lo, min(255, lo + width - 1)))

def classify(interval: Interval) -> bool | None:
    if interval.lo >= THRESHOLD:
        return True
    if interval.hi < THRESHOLD:
        return False
    return None

def exact_answer(value: int, offset: int = 0) -> bool:
    validate_value(value)
    if type(offset) is not int:
        raise ValueError("offsets must be integers")
    shifted = min(255, max(0, value + offset))
    return shifted >= THRESHOLD

def evaluate_plan(value: int, offsets: Iterable[int]) -> PlanReceipt:
    validate_value(value)
    offsets = tuple(offsets)
    if not offsets or any(type(d) is not int for d in offsets):
        raise ValueError("plan must contain one or more integer shifts")
    position = value
    oracle_rows = []
    for delta in offsets:
        position = min(DOMAIN_MAX, max(DOMAIN_MIN, position + delta))
        oracle_rows.append(position >= THRESHOLD)
    oracle = tuple(oracle_rows)
    for tier in PRECISION_TIERS:
        obs = observe(value, tier)
        interval = obs.interval
        intervals, answers, safe = [], [], True
        for delta in offsets:
            interval = interval.shift(delta)
            intervals.append((interval.lo, interval.hi))
            answer = classify(interval)
            if answer is None:
                safe = False
                break
            answers.append(answer)
        if safe:
            if tuple(answers) != oracle:
                raise AssertionError("sound interval decision disagrees with exact oracle")
            return PlanReceipt("COMPLETE", tier, (obs.interval.lo, obs.interval.hi),
                               offsets, tuple(answers), tuple(intervals),
                               PRECISION_TIERS.index(tier), oracle)
    raise AssertionError("exact tier must always decide a finite Ground plan")

def summarize() -> dict:
    cases = [
        {"name": "future-boundary-crossing", "value": 100, "offsets": [0, 40]},
        {"name": "already-above-boundary", "value": 200, "offsets": [0, -20]},
        {"name": "near-boundary-negative", "value": 127, "offsets": [0, 1]},
        {"name": "saturation", "value": 250, "offsets": [20, -130]},
        {"name": "far-from-boundary", "value": 20, "offsets": [0, -10, -10]},
    ]
    rows = [{"case": c, **asdict(evaluate_plan(c["value"], c["offsets"]))} for c in cases]
    return {"experiment": "AOG-004",
            "ground": {"minimum": 0, "maximum": 255, "task": "value >= 128"},
            "precision_tiers_bits": list(PRECISION_TIERS), "cases": rows,
            "cases_checked": len(rows),
            "all_answers_match_exact_oracle": all(
                row["answers"] == row["exact_oracle_answers"] for row in rows),
            "interpretation": "Intervals, never midpoints, determine whether a task answer is safe."}

def main(output: str | None = None) -> dict:
    report = summarize()
    payload = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if output:
        Path(output).write_text(payload, encoding="utf-8")
    else:
        print(payload, end="")
    return report

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--output")
    main(parser.parse_args().output)
