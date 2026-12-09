#!/usr/bin/env python3
"""Reflow a single-day agenda with exact subset search."""
import argparse
import json
import re
import sys
from pathlib import Path


def minute(value, field):
    if not isinstance(value, str) or not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", value):
        raise ValueError(f"{field}: expected HH:MM")
    return int(value[:2]) * 60 + int(value[3:])


def clock(n):
    return f"{n // 60:02d}:{n % 60:02d}"


def parse(doc):
    if not isinstance(doc, dict):
        raise ValueError("expected a JSON object")
    start, end = (minute(doc.get(k), k) for k in ("start", "end"))
    if start >= end:
        raise ValueError("end must be after start (same day)")
    raw_breaks, raw_items = doc.get("breaks", []), doc.get("items")
    if not isinstance(raw_breaks, list) or len(raw_breaks) > 24:
        raise ValueError("breaks must be a list of up to 24 intervals")
    if not isinstance(raw_items, list) or len(raw_items) > 16:
        raise ValueError("items must be a list of up to 16 agenda items")
    breaks = []
    for item in raw_breaks:
        if not isinstance(item, dict):
            raise ValueError("each break must be an object")
        a, b = (minute(item.get(k), f"break {k}") for k in ("start", "end"))
        label = item.get("label", "Break")
        if not (start <= a < b <= end) or not isinstance(label, str) or not (0 < len(label) <= 120):
            raise ValueError("break interval or label is invalid")
        breaks.append((a, b, label))
    breaks.sort()
    if any(x[1] > y[0] for x, y in zip(breaks, breaks[1:])):
        raise ValueError("breaks overlap")
    items, ids = [], {}
    for item in raw_items:
        if not isinstance(item, dict):
            raise ValueError("each item must be an object")
        key, duration = item.get("id"), item.get("minutes")
        if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", key):
            raise ValueError("invalid item id")
        if key in ids:
            raise ValueError(f"duplicate item: {key}")
        ids[key] = len(items)
        low = minute(item.get("earliest", clock(start)), key + " earliest")
        high = minute(item.get("latestEnd", clock(end)), key + " latestEnd")
        fixed = minute(item["fixed"], key + " fixed") if "fixed" in item else None
        priority = item.get("priority", 0)
        after = item.get("after", [])
        if type(duration) is not int or not 1 <= duration <= 1439:
            raise ValueError(f"{key}: minutes outside 1..1439")
        if type(priority) is not int or not 0 <= priority <= 100:
            raise ValueError(f"{key}: priority outside 0..100")
        if not start <= low < high <= end:
            raise ValueError(f"{key}: invalid window")
        if fixed is not None and not low <= fixed <= high - duration:
            raise ValueError(f"{key}: fixed slot is outside its window")
        if not isinstance(after, list) or any(not isinstance(d, str) for d in after) or len(set(after)) != len(after):
            raise ValueError(f"{key}: after must be a list of unique IDs")
        items.append((key, duration, low, high, fixed, priority, after))
    deps = []
    for key, *_, after in items:
        if any(d not in ids for d in after):
            raise ValueError(f"{key}: unknown dependency")
        deps.append(sum(1 << ids[d] for d in after))
    visited = 0
    while True:
        expandable = sum(1 << i for i, d in enumerate(deps) if not (d & ~visited))
        if expandable == visited:
            break
        visited = expandable
    if visited != (1 << len(items)) - 1:
        raise ValueError("dependency cycle")
    return start, end, breaks, items, deps


def reflow(start, end, breaks, items, deps):
    n = len(items)
    locks = sorted((fixed, fixed + duration, i) for i, (_, duration, _, _, fixed, _, _) in enumerate(items)
                   if fixed is not None)
    solid = sorted([(a, b) for a, b, _ in breaks] + [(a, b) for a, b, _ in locks])
    if any(x[1] > y[0] for x, y in zip(solid, solid[1:])):
        return {"status": "fixed_conflict", "reason": "fixed items overlap each other or a break"}

    def gap(time, duration, barriers):
        for a, b, *_ in barriers:
            if time + duration <= a:
                break
            if time < b:
                time = b
        return time

    mandatory = sum(1 << i for _, _, i in locks)
    finish = {0: start}
    previous = {}
    scores = {0: 0}
    best = None
    for mask in range(1 << n):
        if mask not in finish:
            continue
        t = finish[mask]
        if (mask & mandatory) == mandatory:
            rank = (mask.bit_count(), scores[mask], -t)
            if best is None or rank > best[0]:
                best = (rank, mask)
        next_lock = next((slot for slot in locks if not (mask & (1 << slot[2]))), (end, end, -1))
        for i, (_, duration, lo, hi, fixed, priority, _) in enumerate(items):
            bit = 1 << i
            if mask & bit or deps[i] & ~mask:
                continue
            if fixed is None:
                placed = gap(max(t, lo), duration, breaks)
                if placed + duration > min(hi, next_lock[0]):
                    continue
            else:
                if i != next_lock[2] or t > fixed:
                    continue
                placed = fixed
            new = mask | bit
            if placed + duration < finish.get(new, end + 1):
                finish[new] = placed + duration
                previous[new] = (mask, i, placed)
                scores[new] = scores[mask] + priority

    if best is None:
        return {"status": "fixed_conflict", "reason": "no schedule satisfies fixed starts and prerequisites"}
    selected = best[1]
    result = [{"kind": "break", "label": label, "start": clock(a), "end": clock(b)}
              for a, b, label in breaks]
    mask = selected
    while mask:
        mask, i, t = previous[mask]
        key, duration, _, _, fixed, _, _ = items[i]
        result.append({"kind": "item", "id": key, "start": clock(t), "end": clock(t + duration),
                       "fixed": fixed is not None})
    result.sort(key=lambda row: row["start"])
    omitted = []
    for i, (key, duration, lo, hi, _, _, after) in enumerate(items):
        if selected & (1 << i):
            continue
        missing = [items[j][0] for j in range(n) if (deps[i] & ~selected) & (1 << j)]
        if missing:
            reason = "prerequisite_unscheduled"
        elif gap(lo, duration, solid) + duration > hi:
            reason = "no_gap_between_fixed_slots_and_breaks"
        else:
            reason = "not_in_optimal_agenda_under_windows_and_dependencies"
        omitted.append({"id": key, "reason": reason, "unscheduledPrerequisites": missing})
    return {"status": "partial" if omitted else "complete", "agenda": result, "unscheduled": omitted}


def unique_object(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError(f"duplicate JSON key: {key}")
        value[key] = item
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    args = parser.parse_args()
    try:
        with args.input.open("rb") as f:
            data = f.read(256 * 1024 + 1)
        if len(data) > 256 * 1024:
            raise ValueError("input exceeds 256 KiB")
        result = reflow(*parse(json.loads(data.decode("utf-8"), object_pairs_hook=unique_object)))
    except (OSError, ValueError, RecursionError) as exc:
        print(f"Invalid input: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result["status"] == "complete" else 1


if __name__ == "__main__":
    sys.exit(main())
