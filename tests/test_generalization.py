"""Metamorphic replay: change the question and vocabulary, keep evidence fixed."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase

from nr_rca.catalog import open_catalog
from nr_rca.contracts import Scope
from nr_rca.controller import investigate


class GeneralizationTest(IsolatedAsyncioTestCase):
    async def test_unseen_families_checks_and_freeform_intents(self):
        data = json.loads((Path(__file__).resolve().parents[1] / "examples/region.json").read_text())
        names = {c["id"]: f"operation-{i}" for i, c in enumerate(data["checks"])}
        for check in data["checks"]:
            check["id"] = names[check["id"]]
        for record in data["records"]:
            record["check"] = names[record["check"]]
        for row in data["rows"]:
            row["family"] = "new-provider-family"

        class Observer:
            async def choose(self, intent, candidates):
                observed.append(intent)
                return candidates[0].action

        with TemporaryDirectory() as directory:
            path = Path(directory) / "snapshot.json"
            path.write_text(json.dumps(data))
            for question in ("Investigate this window", "I suspect TX power", "這段時間發生了什麼？"):
                with self.subTest(question=question):
                    observed = []
                    r = await investigate(open_catalog(path), question, Scope(), planner=Observer())
                    self.assertTrue(observed)
                    self.assertEqual(set(observed), {question})
                    self.assertFalse(any("planner_fallback" in a or "error" in a for a in r["audit"]))
                    self.assertEqual({e["episode"]["id"]: [c["rule"] for c in e["claims"]]
                                      for e in r["episodes"]},
                                     {"UL17":["cross_sim_block"], "UL21":["peer_failure"]})
