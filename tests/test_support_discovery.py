import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase

from nr_rca.catalog import open_catalog
from nr_rca.contracts import Scope
from nr_rca.controller import investigate

SOURCE = "https://github.com/srsran/srsRAN_Project/discussions/1292"


class SupportDiscoveryGate(IsolatedAsyncioTestCase):
    async def replay(self, limit, pages, transform=None, planner=None, max_checks=24):
        # Layout and join keys are synthetic. Labels paraphrase existing posts.
        def row(subject, family, attempt, label, **extra):
            return dict(subject_id=subject, family=family, attempt=attempt, label=label,
                        sim="1", cg="0", cc="0", citation=SOURCE, **extra)
        rows = [
            row("a", "msg3", "failed", "Msg3 CRC failure", cohort="paired",
                failures=1, opportunities=1, baseline_rate=0),
            row("b", "prach", "example", "Responder's illustration"),
            row("c", "prach", "failed", "Detector estimated 928.12 microseconds"),
            row("d", "rar", "failed", "Scheduled RAR timing advance field was 1782"),
            row("e", "msg3", "passed", "Successful Msg3 decode", cohort="paired",
                failures=0, opportunities=1, baseline_rate=0),
        ]
        for i, record in enumerate(rows):
            record["frc"] = i
        if transform:
            transform(rows)
        data = dict(format="region-replay-v1", snapshot="gate", provider=dict(session_id="test",
                    capture_fingerprint="layout"), rows=rows, page_size=2, support_limit=limit,
                    checks=[], conclusions=[], records=[])
        if planner is not None:
            data["checks"] = [dict(id="inspect", question="Inspect this episode", produces=["observed"])]
        with TemporaryDirectory() as root:
            path = Path(root)/"fixture.json"
            path.write_text(json.dumps(data))
            return await investigate(open_catalog(path), "What warrants inspection?", Scope(), max_pages=pages, planner=planner, max_checks=max_checks)

    async def test_support_recall_at_three(self):
        expected = {"c","d","e"}  # scorer only
        for limit, pages, hits in [(0,3,0),(3,1,0),(2,3,2),(3,3,3)]:
            with self.subTest(limit=limit,pages=pages):
                r = await self.replay(limit,pages)
                candidate, = r["episodes"]
                self.assertEqual(candidate["episode"]["id"], "a")
                packet = r["coverage"]["supporting_records"]["a"]
                ids = {s["subject_id"] for s in packet}
                self.assertLessEqual(len(packet),limit)
                self.assertTrue(ids <= expected)
                self.assertEqual(len(ids),hits)
                self.assertFalse(candidate["claims"])

    async def test_identity_collisions_and_missing_link(self):
        for reverse in (False, True):
            for missing in (False, True):
                with self.subTest(reverse=reverse, missing=missing):
                    def collide(rows):
                        rar = rows[3]
                        for field in ("sim", "cg", "cc"):
                            rows.append({**rar, field: "9", "subject_id": "other-" + field})
                        rows.append({**rar, "attempt": "other", "subject_id": "other-attempt"})
                        if missing:
                            rar.pop("attempt")
                        if reverse:
                            rows.reverse()

                    report = await self.replay(3, 5, collide)
                    coverage = report["coverage"]
                    selected = {r["subject_id"]: r["relation"]
                                for r in coverage["supporting_records"]["a"]}
                    expected = {"c": "same_attempt", "e": "successful_comparison"}
                    if not missing:
                        expected["d"] = "same_attempt"
                    self.assertEqual(selected, expected)
                    self.assertEqual("a" in coverage["attribution_gaps"], missing)
                    if missing:
                        self.assertIn("rar", coverage["attribution_gaps"]["a"])

    async def test_planner_receives_only_visible_support(self):
        class Planner:
            async def choose(self, intent, candidates):
                self.subjects = candidates[0].supporting_subjects
                return candidates[0].action
        planner = Planner()
        await self.replay(3, 1, planner=planner)
        self.assertEqual(planner.subjects, ())
        await self.replay(3, 3, planner=planner)
        self.assertEqual({s["subject_id"] for s in planner.subjects}, {"c","d","e"})

    async def test_budgeted_inspection_path(self):
        from nr_rca.evaluate import score

        class Probe:
            async def choose(self, intent, candidates):
                for candidate in candidates:
                    if candidate.action.target and any(h["family"] == "rar" and
                            h["subject_id"] == candidate.action.target for h in candidate.supporting_subjects):
                        return candidate.action
                return candidates[0].action

        for reverse in (False, True):
            for withhold in (False, True):
                with self.subTest(reverse=reverse, withhold=withhold):
                    def layout(rows):
                        if withhold:
                            rows[3].pop("attempt")
                        if reverse:
                            rows.reverse()
                    report = await self.replay(3, 4, layout, Probe(), max_checks=1)
                    metrics = score(report, {"a":[]}, {"a":["d"]})
                    self.assertEqual(metrics["checks"], 1)
                    self.assertEqual(metrics["missing_required_inspections"], [("a","d")] if withhold else [])
                    self.assertEqual(metrics["inspected_path"], [] if withhold else [("a","d")])
                    if withhold:
                        self.assertIn("rar", report["coverage"]["attribution_gaps"]["a"])
