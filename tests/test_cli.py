import itertools
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class CLI(unittest.TestCase):
    def invoke(self, items=(), breaks=(), end="09:30", raw=None):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "agenda.json"
            p.write_text(raw if raw is not None else json.dumps({
                "start": "09:00", "end": end, "breaks": breaks, "items": items
            }), encoding="utf-8")
            result = subprocess.run([sys.executable, str(ROOT / "agenda.py"), str(p)],
                                    text=True, capture_output=True)
        return result.returncode, json.loads(result.stdout) if result.stdout else result.stderr

    def test_sample(self):
        r = subprocess.run([sys.executable, str(ROOT / "agenda.py"), str(ROOT / "examples/revised.json")],
                           text=True, capture_output=True)
        self.assertEqual(r.returncode, 1)
        doc = json.loads(r.stdout)
        self.assertEqual([row.get("id", row.get("label")) for row in doc["agenda"]],
                         ["briefing", "review", "Break", "decisions", "questions"])
        self.assertEqual(doc["unscheduled"][0]["id"], "incident-appendix")

    def test_fixed_with_required_dependency(self):
        code, doc = self.invoke([
            {"id":"finish", "minutes":10, "fixed":"09:15", "after":["prep"]},
            {"id":"prep", "minutes":5, "earliest":"09:05"},
        ])
        self.assertEqual(code, 0)
        self.assertEqual([x["start"] for x in doc["agenda"]], ["09:05", "09:15"])

    def test_conflict_break(self):
        code, doc = self.invoke([{"id":"locked", "minutes":20, "fixed":"09:05"}],
                                [{"start":"09:15", "end":"09:20"}])
        self.assertEqual((code, doc["status"]), (1, "fixed_conflict"))

    def test_conflict_dependency(self):
        code, doc = self.invoke([
            {"id":"prep", "minutes":12},
            {"id":"sleep", "minutes":10, "fixed":"09:10", "after":["prep"]},
        ])
        self.assertEqual((code, doc["status"]), (1, "fixed_conflict"))

    def test_exact_search_beats_input_order(self):
        code, doc = self.invoke([
            {"id":"late", "minutes":15},
            {"id":"soon", "minutes":15, "latestEnd":"09:15"},
        ])
        self.assertEqual(code, 0)
        self.assertEqual([x["id"] for x in doc["agenda"]], ["soon", "late"])

    def test_omissions_are_explained(self):
        code, doc = self.invoke([
            {"id":"overlap", "minutes":8, "earliest":"09:10", "latestEnd":"09:20"},
            {"id":"dependent", "minutes":5, "after":["overlap"]},
        ], [{"start":"09:10", "end":"09:15"}])
        self.assertEqual(code, 1)
        self.assertEqual([x["reason"] for x in doc["unscheduled"]],
                         ["no_gap_between_fixed_slots_and_breaks", "prerequisite_unscheduled"])
        self.assertEqual(doc["unscheduled"][1]["unscheduledPrerequisites"], ["overlap"])

    def test_unknown_cycle_and_bad_json(self):
        for items, message in [
            ([{"id":"a", "minutes":2, "after":["b"]}], "unknown dependency"),
            ([{"id":"a", "minutes":2, "after":["b"]},
              {"id":"b", "minutes":2, "after":["a"]}], "dependency cycle"),
            ([{"id":"a", "minutes":True}], "minutes")
        ]:
            with self.subTest(message=message):
                code, error = self.invoke(items)
                self.assertEqual(code, 2)
                self.assertIn(message, error)
        self.assertEqual(self.invoke(raw='{"start":"09:00","start":"10:00"}')[0], 2)

    def test_deterministic_and_maximum_against_brute_force(self):
        rng = random.Random(141)
        for _ in range(20):
            def fmt(t):
                return f"09:{t:02d}"
            items = []
            spec = []
            for i in range(5):
                lo, hi, d, priority = rng.randrange(16), rng.randrange(20, 31), rng.randrange(3, 12), rng.randrange(11)
                items.append(dict(id=str(i), minutes=d, earliest=fmt(lo), latestEnd=fmt(hi), priority=priority))
                spec.append((lo, hi, d, priority))
            rank = (0, 0, 0)
            for n in range(1, 6):
                for order in itertools.permutations(range(5), n):
                    t = score = 0
                    for i in order:
                        lo, hi, d, p = spec[i]
                        t = max(t, lo) + d
                        if t > hi:
                            break
                        score += p
                    else:
                        rank = max(rank, (n, score, -t))
            c, doc = self.invoke(items)
            scheduled = doc["agenda"]
            score = sum(spec[int(x["id"])][3] for x in scheduled)
            t = int(scheduled[-1]["end"][-2:]) if scheduled else 0
            self.assertEqual((len(scheduled), score, -t), rank)
            self.assertEqual((c, doc), self.invoke(items))


if __name__ == "__main__":
    unittest.main()
