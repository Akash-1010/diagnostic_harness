import tempfile
import unittest
from pathlib import Path

from nr_rca.agents import DeepPlanner, DeepEvidenceWorker, DeepInterpreter
from nr_rca.catalog import JsonCatalog
from nr_rca.contracts import Candidate, Action, Observation, Scope
from nr_rca.controller import investigate
from nr_rca.learning import RoutingHistory
from nr_rca.radio import GapContext, gap_constraint
from pydantic_ai.models.test import TestModel


class HarnessTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.cat = JsonCatalog(Path(__file__).resolve().parents[1] / "examples/uplink.json")

    async def test_discovery_and_correction(self):
        report = await investigate(self.cat, "what went wrong?", Scope())
        first, second = report["episodes"]
        self.assertEqual(first["claims"][0]["rule"], "cross_sim_block")
        self.assertIn("rf_power", first["gated"])
        self.assertEqual(second["facts"]["execution"], "executed")
        self.assertIn("arbitration", second["gated"])
        self.assertEqual(second["claims"][0]["level"], "localized")
        self.assertEqual(report["stop"], "agenda_exhausted")

    async def test_dependent_evidence_retracted(self):
        # Force arbitration to run before the corrected join arrives.
        self.cat.checks = tuple(c.model_copy(update={"priority": 1}) if c.id == "rf" else c
                                for c in self.cat.checks)
        rec = self.cat.records[("UL17", "arbitration")]
        self.cat.records[("UL21", "arbitration")] = rec.model_copy(update={"episode":"UL21"})
        report = await investigate(self.cat, "why?", Scope(cc="CC1"))
        self.assertTrue(any(a.get("action", {}).get("check") == "arbitration" for a in report["audit"]))
        self.assertNotIn("blocker", report["episodes"][0]["facts"])

    async def test_disagreement_and_citation_rejection(self):
        key = ("UL21", "rf")
        f = self.cat.records[key]
        self.cat.records[key] = f.model_copy(update={"observations": (f.observations[0].model_copy(
            update={"supersedes": ()}),)})
        report = await investigate(self.cat, "why?", Scope(cc="CC1"))
        self.assertIn("execution", report["episodes"][0]["conflicts"])
        self.assertEqual(report["episodes"][0]["claims"], [])
        async def forged(e, c):
            trusted = await self.cat.run(e, c)
            return trusted.model_copy(update={"observations": (Observation(
                key=c.produces[0], value="bad", source="other-sim"),)})
        report = await investigate(self.cat, "why?", Scope(), workers={"catalog": forged})
        self.assertTrue(all("error" in entry for entry in report["audit"]))

    async def test_limits_empty_scope_and_learning(self):
        r = await investigate(self.cat, "", Scope(sim="absent"))
        self.assertEqual(r["stop"], "no_candidate")
        r = await investigate(self.cat, "", Scope(), max_checks=1, max_episodes=1)
        self.assertEqual(r["stop"], "budget_exhausted")
        self.assertTrue(r["discovery_truncated"])
        with tempfile.TemporaryDirectory() as root:
            history = RoutingHistory(Path(root) / "history.db")
            history.review(r, "buildA", "UL17", "gap", True)
            history.review(r, "buildA", "UL17", "gap", True)
            self.assertEqual(history.adjustments("buildA"), {"gap": 2})
            self.assertEqual(history.adjustments("buildB"), {})

    async def test_real_framework_dispatch_without_api_key(self):
        action = Action(episode="UL17", check="gap")
        model = TestModel(custom_output_args={"action": action.model_dump()})
        planner = DeepPlanner(model)
        result = await planner.choose("why?", [Candidate(action=action, question="gap?",
            episode_summary="stall", known={}, conflicts=[])])
        self.assertEqual(result, action)
        e, c = self.cat.episodes[0], self.cat.checks[0]
        f = await self.cat.run(e, c)
        worker = DeepEvidenceWorker(TestModel(custom_output_args=f.model_dump(mode="json")), self.cat)
        self.assertEqual(await worker(e, c), f)
        interpreter = DeepInterpreter(TestModel(custom_output_args={"hypotheses":[]}))
        self.assertEqual((await interpreter.interpret("why?", e, {}, [])).hypotheses, ())

    def test_gap_scope_and_exceptions(self):
        ctx = GapContext(episode="one", source="trace", spec_version="38.321-v18.5.0",
                         activated=True, applies_to_cell=True, occasion_in_gap=True, role="ordinary_ul_sch")
        self.assertEqual(gap_constraint(ctx), "gap_suppresses")
        for role in ["msg3", "msga_payload"]:
            self.assertEqual(gap_constraint(ctx.model_copy(update={"role":role})), "evaluate_ra_exception")
        self.assertEqual(gap_constraint(ctx.model_copy(update={"activated":None})), "unknown")
        self.assertEqual(gap_constraint(ctx.model_copy(update={"applies_to_cell":False})), "no_gap_bar")
