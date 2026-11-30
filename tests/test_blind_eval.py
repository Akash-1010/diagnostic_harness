import json
from pathlib import Path
from unittest import IsolatedAsyncioTestCase
from pydantic_ai.models.test import TestModel
from nr_rca.agents import DeepPlanner
from nr_rca.blind_eval import Meter, experiment
from nr_rca.contracts import Action, Candidate

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


class BlindGate(IsolatedAsyncioTestCase):
    async def test_matrix_and_attribution(self):
        truth = json.loads((EXAMPLES/"msg3.truth.json").read_text())
        runs = await experiment(EXAMPLES/"msg3.blind.json", truth)
        self.assertEqual(len(runs), 48)
        for run in runs:
            self.assertLessEqual(run["checks"], run["budget"])
            self.assertFalse(run["wrong_attempt_inspections"])
            self.assertFalse(run["withheld_handle_inspected"])
            self.assertEqual(run["attribution_gap_reported"], run["withheld"])
            if run["budget"] == 4:
                self.assertTrue(run["completed_evidence_path"])

    async def test_model_meter(self):
        action = Action(episode="s0", check="inspect_support", target="s2")
        meter = Meter(TestModel(custom_output_args={"action":action.model_dump()}))
        choice = await DeepPlanner(meter).choose("Inspect", [Candidate(action=action, question="Inspect?",
                                                   episode_summary="CRC failure", known={}, conflicts=[])])
        self.assertEqual(choice, action)
        self.assertGreater(meter.calls, 0)
