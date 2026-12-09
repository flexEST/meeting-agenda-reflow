# Meeting Agenda Reflow

Reschedule a single day's agenda after an item is added, removed, or shortened. Reserve explicit breaks and fixed-start items, then fit as many other items as possible without squeezing them past their windows or placing them before prerequisites. Review a machine-readable list of anything left off the agenda. Local only: no calendar or network access. Examples are synthetic.

## Run

Requires Python 3.10+; no packages to install.

```sh
python3 agenda.py examples/revised.json
python3 -m unittest discover -s tests -v
```

The demo keeps a 09:15 review and a 09:25 break. It places four items and chooses questions over a lower-priority appendix that cannot also fit. The partial demo intentionally exits 1.

## Input

The JSON object accepts `start`, `end`, `breaks` (optional), and `items`. All times are same-day 24-hour local-clock strings (`HH:MM`); there is no time-zone conversion or overnight support.

- Each break is an object with `start`, `end`, and an optional `label`. Breaks are reserved intervals, not agenda items.
- Each item needs an `id` and positive integer `minutes`. It may include `earliest` and `latestEnd` (defaults to meeting start/end), a mandatory `fixed` start, and an `after` list of prerequisite IDs. A prerequisite must finish by this item's start. Items cannot be split into pieces.
- `priority` defaults to 0 and ranges from 0–100. Every item except those with a `fixed` start is optional. Fixed items can still require other items.
- A maximum of 16 items, 24 breaks and 256 KiB of input keeps this offline solver bounded. Duplicate IDs, unknown dependencies, cycles, invalid windows, bad JSON, and overlapping breaks are input errors.

## What is optimized?

Among feasible agendas that include all fixed items and respect breaks, the solver maximizes the number of placed items, then their total priority, then favors the earliest final agenda-item finish. Ties after those rules are deterministic and can depend on input item order. The solver stores the earliest finish for each placed subset: an earlier finish never rules out a later option because unused time is allowed. Fixed slots restrict progression through the agenda. Breaks still appear in the report even if the final item ends earlier.

Omissions identify missing prerequisites, a window with no room around fixed slots or breaks, or exclusion from the selected optimal agenda. The last explanation is not a claim that the item could never fit in an alternative agenda. If fixed intervals collide or a required prerequisite cannot be completed before a fixed start, the tool reports a conflict rather than dropping a fixed item.

Exit **0** for a complete plan, **1** for a partial plan or a fixed-slot conflict, **2** for invalid input. Both complete and partial plans have agenda rows in time order, plus an `unscheduled` list. An impossible fixed-slot plan is an object with status `fixed_conflict` and a reason, without a proposed agenda.

MIT licensed.
