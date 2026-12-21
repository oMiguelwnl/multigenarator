"""Replay numeric Highlight events offline. No network, database, or source text required."""

import argparse
import json
from collections import defaultdict
from decimal import Decimal
from math import ceil
from pathlib import Path
from statistics import mean, median


def events(path):
    with path.open(encoding="utf-8-sig") as source:
        for line in source:
            yield json.loads(line)


def usage(paths):
    calls = tokens = priced = 0
    cost = Decimal(0)
    for path in paths:
        for row in events(path):
            if row["n"] != "llm":
                continue
            calls += 1
            tokens += row.get("prompt_tokens", 0) + row.get("completion_tokens", 0)
            if row.get("cost") is not None:
                cost += Decimal(str(row["cost"]))
                priced += 1
    return {"calls": calls, "tokens": tokens, "priced": priced, "usd_observed": str(cost) if priced else None}


def replay(pairs, texts, size, workers, overlap):
    # A single pair in flight, with its word and sentence using separate worker slots.
    elapsed = ready = 0.0
    delays = []
    for index in range(size):
        elapsed += texts[index % len(texts)]
        if overlap:
            elapsed = max(elapsed, ready)
        pair = pairs[index % len(pairs)]
        duration = sum(pair) if workers == 1 else max(pair)
        ready = elapsed + duration
        if not overlap:
            elapsed = ready
        delays.append(duration)
    delays.sort()
    return dict(cards=size, workers=workers, overlap=overlap, simulated_seconds=round(ready, 3),
                cards_per_minute=round(60 * size / ready, 3), mean_pair=round(mean(delays), 4),
                median_pair=round(median(delays), 4), p95_pair=round(delays[ceil(size * .95)-1], 4),
                p99_pair=round(delays[ceil(size * .99)-1], 4))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audio", type=Path, required=True)
    parser.add_argument("--text", type=Path, required=True)
    parser.add_argument("--usage", nargs="+", type=Path, required=True)
    options = parser.parse_args()
    by_key = defaultdict(dict)
    for event in events(options.audio):
        if event["n"] == "asset":
            pair = by_key[event["key"]]
            if event["kind"] in pair:
                raise ValueError("Repeated asset in input trace")
            pair[event["kind"]] = event["s"]
    pairs = [(row["word"], row["sentence"]) for row in by_key.values()]
    trace = list(events(options.text))
    starts = sorted(row["t"] for row in trace if row["n"] == "candidate")
    end, = (row["t"] + row["s"] for row in trace if row["n"] == "text")
    texts = [b-a for a, b in zip(starts, starts[1:] + [end], strict=True)]
    if not pairs or not texts or min(texts) < 0:
        raise ValueError("Expected one complete sequential text and audio trace")
    print(json.dumps(dict(
        mode="simulation, all texts accepted, cyclic samples, unchanged latency, no extra throttling or export",
        usage=usage(options.usage),
        scenarios=[replay(pairs, texts, n, workers, overlap) for n in (100, 500, 1000, 5000, 10000)
                   for workers in (1, 2) for overlap in (False, True)],
    ), indent=2))


if __name__ == "__main__":
    main()
