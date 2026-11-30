import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase

from nr_rca.catalog import open_catalog
from nr_rca.contracts import Scope
from nr_rca.controller import investigate

SOURCE = "https://github.com/srsran/srsRAN_Project/discussions/1292"


class SupportDiscoveryGate(IsolatedAsyncioTestCase):
    async def replay(self, limit, pages):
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
        data = dict(format="region-replay-v1", snapshot="gate", provider=dict(session_id="test",
                    capture_fingerprint="layout"), rows=rows, page_size=2, support_limit=limit,
                    checks=[], conclusions=[], records=[])
        with TemporaryDirectory() as root:
            path = Path(root)/"fixture.json"
            path.write_text(json.dumps(data))
            return await investigate(open_catalog(path), "What warrants inspection?", Scope(), max_pages=pages)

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
