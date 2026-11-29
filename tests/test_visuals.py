import unittest
from nr_rca.visuals import investigation_figures


class OutputFiguresTest(unittest.TestCase):
    def test_values_and_citations(self):
        episode = dict(id="x", sim="1", cc="2", time_ns=123, sources=["src"], summary="stall")
        audit = [{"planner_fallback": "timeout"}, {"action": {"episode": "x"}, "error": "timeout"}]
        timeline, effort = investigation_figures([{"episode": episode}], audit)
        self.assertEqual(timeline["data"][0]["sources"], ["src"])
        self.assertEqual(timeline["data"][0]["x"], 123)
        self.assertEqual(effort["data"][0]["value"], 1)
        self.assertEqual(investigation_figures([], []), [])
