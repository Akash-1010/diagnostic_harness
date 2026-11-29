"""Paired replay: change evidentiary support while keeping the symptom fixed."""
import json
import tempfile
import unittest
from pathlib import Path

from nr_rca.catalog import JsonCatalog
from nr_rca.contracts import Scope
from nr_rca.controller import investigate


class MissingEvidenceReplay(unittest.IsolatedAsyncioTestCase):
    async def test_broad_intent_with_and_without_decisive_arbitration_evidence(self):
        fixture = Path(__file__).resolve().parents[1] / "examples/uplink.json"
        original = json.loads(fixture.read_text())
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "snapshot.json"
            for available in (True, False):
                with self.subTest(arbitration_evidence=available):
                    data = dict(original)
                    if not available:
                        data["records"] = [r for r in original["records"] if r["check"] != "arbitration"]
                    path.write_text(json.dumps(data))
                    report = await investigate(JsonCatalog(path), "What went wrong?", Scope(), max_checks=16)
                    episodes = {e["episode"]["id"]: e for e in report["episodes"]}
                    claims = [c["rule"] for c in episodes["UL17"]["claims"]]
                    self.assertEqual(claims, ["cross_sim_block"] if available else [])
                    self.assertEqual(episodes["UL21"]["claims"][0]["level"], "localized")
                    actions = [a["action"] for a in report["audit"] if "action" in a]
                    self.assertNotIn({"episode": "UL17", "check": "rf_power"}, actions)
                    self.assertLessEqual(len(actions), 16)
                    self.assertEqual(report["stop"], "agenda_exhausted")
