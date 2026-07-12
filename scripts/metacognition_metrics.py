"""Metacognition metrics — compare thinking quality across sessions.

Usage:
  python scripts/metacognition_metrics.py session_export.txt
  python scripts/metacognition_metrics.py backend/session_history.log

Supports two formats:
  1. Dashboard export ("═══ Такт N [phase/type] ═══ ...")
  2. session_history.log (one JSON object per line)

Metrics:
  - thought-type distribution (how much of each thinking kind actually happened)
  - evaluative share: (appraisal + analysis + hypothesis) / all typed ticks
  - L1 verdict totals and per-direction aggregates (new sessions only)
  - L3 review count (new sessions only)
  - longest uninterrupted stretch without an evaluative tick (tunnel proxy)
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path

EVALUATIVE = {"appraisal", "analysis", "hypothesis"}

EXPORT_TICK_RE = re.compile(r"═══ Такт (\d+) \[(\w*)/([\w-]*)\]")


def parse_export(text: str):
    """Parse the dashboard export format. Yields (tick, thought_type, extra)."""
    for match in EXPORT_TICK_RE.finditer(text):
        tick = int(match.group(1))
        thought_type = match.group(3) or "untyped"
        yield tick, thought_type, {}


def parse_history_log(path: Path):
    """Parse session_history.log (JSONL). Yields (tick, thought_type, extra)."""
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            parsed = entry.get("parsed", {})
            tick = int(entry.get("iteration", 0))
            thought_type = str(parsed.get("thought_type", "untyped"))
            extra = {}
            if parsed.get("event_kind") == "appraisal" and isinstance(parsed.get("appraisal"), dict):
                extra["appraisal"] = parsed["appraisal"]
            if parsed.get("event_kind") == "review" and isinstance(parsed.get("review"), dict):
                extra["review"] = parsed["review"]
            yield tick, thought_type, extra


def analyze(records):
    type_counts: Counter = Counter()
    verdicts: Counter = Counter()
    directions: dict = {}
    reviews = 0
    max_tick = 0

    # tunnel proxy: longest run of consecutive ticks with no evaluative type
    last_eval_tick = 0
    longest_gap = 0
    gap_range = (0, 0)

    for tick, thought_type, extra in records:
        max_tick = max(max_tick, tick)
        type_counts[thought_type] += 1

        if thought_type in EVALUATIVE:
            gap = tick - last_eval_tick
            if gap > longest_gap:
                longest_gap = gap
                gap_range = (last_eval_tick, tick)
            last_eval_tick = tick

        appraisal = extra.get("appraisal")
        if appraisal:
            verdict = appraisal.get("verdict", "neutral")
            direction = appraisal.get("direction", "unlabeled")
            verdicts[verdict] += 1
            d = directions.setdefault(direction, Counter())
            d[verdict] += 1

        if extra.get("review"):
            reviews += 1

    # trailing gap (session ended without evaluation)
    tail_gap = max_tick - last_eval_tick
    if tail_gap > longest_gap:
        longest_gap = tail_gap
        gap_range = (last_eval_tick, max_tick)

    return {
        "type_counts": type_counts,
        "verdicts": verdicts,
        "directions": directions,
        "reviews": reviews,
        "max_tick": max_tick,
        "longest_gap": longest_gap,
        "gap_range": gap_range,
    }


def report(stats, source: str):
    typed_total = sum(stats["type_counts"].values())
    evaluative_total = sum(stats["type_counts"][t] for t in EVALUATIVE)
    share = (evaluative_total / typed_total * 100) if typed_total else 0.0

    print(f"\n=== Metacognition metrics: {source} ===")
    print(f"ticks (max): {stats['max_tick']}   typed events: {typed_total}")
    print("\nThought-type distribution:")
    for thought_type, count in stats["type_counts"].most_common():
        marker = " *" if thought_type in EVALUATIVE else ""
        print(f"  {thought_type:<18} {count}{marker}")
    print(f"\nEvaluative share (appraisal+analysis+hypothesis): {share:.1f}%")
    print(f"Longest stretch without evaluative thinking: {stats['longest_gap']} ticks "
          f"(ticks {stats['gap_range'][0]}–{stats['gap_range'][1]})  ← tunnel proxy")

    if stats["verdicts"]:
        print(f"\nL1 verdicts: {dict(stats['verdicts'])}")
        print("Per-direction:")
        for direction, counter in sorted(stats["directions"].items(),
                                         key=lambda kv: -sum(kv[1].values())):
            total = sum(counter.values())
            print(f"  {direction:<40} actions={total} "
                  f"advanced={counter['advanced']} neutral={counter['neutral']} failed={counter['failed']}")
        print(f"L3 reviews: {stats['reviews']}")
    else:
        print("\nNo L1/L3 records (baseline session — metacognition not yet active).")


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    path = Path(sys.argv[1])
    if not path.exists():
        print(f"File not found: {path}")
        sys.exit(1)

    head = path.read_text(encoding="utf-8", errors="replace")[:2000]
    if head.lstrip().startswith("{"):
        records = list(parse_history_log(path))
    else:
        records = list(parse_export(path.read_text(encoding="utf-8", errors="replace")))

    if not records:
        print("No parsable records found.")
        sys.exit(1)

    report(analyze(records), str(path))


if __name__ == "__main__":
    main()
