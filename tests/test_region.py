import json
import tempfile
import unittest
from pathlib import Path
from nr_rca.catalog import open_catalog
from nr_rca.contracts import Advice, Scope
from nr_rca.controller import investigate

FIXTURE = Path(__file__).resolve().parents[1] / "examples/region.json"


class RegionReplayTest(unittest.IsolatedAsyncioTestCase):
    async def test_blind_paging_and_clock(self):
        catalog = open_catalog(FIXTURE)
        partial = await investigate(catalog, "what happened?", Scope(), max_pages=1)
        self.assertEqual(partial["episodes"], [])
        self.assertTrue(partial["discovery_truncated"])
        report = await investigate(catalog, "what happened?", Scope(), max_pages=2)
        self.assertEqual(report["coverage"]["scanned"], 4)
        self.assertEqual(report["figures"][0]["unit"], "FRC")
        self.assertEqual(report["episodes"][0]["claims"][0]["rule"], "cross_sim_block")
        self.assertTrue(any(e["previous"]=="suppressed" and e["current"]=="executed"
                            for e in report["revisions"]))

    async def test_bounds_selectors_and_clock_mismatch(self):
        raw = json.loads(FIXTURE.read_text())
        raw["rows"][2]["subject_id"] = None
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/"snap.json"
            path.write_text(json.dumps(raw))
            catalog = open_catalog(path)
            report = await investigate(catalog, "", Scope(start_frc=102,end_frc=103))
            self.assertEqual(report["coverage"]["missing_selectors_or_inspection"], 1)
            self.assertFalse(report["episodes"])
            with self.assertRaises(ValueError):
                await investigate(catalog, "", Scope(start_ns=100))

    async def test_premature_finish_and_challenge(self):
        class Advisor:
            calls = 0
            async def review(self, intent, candidates):
                self.calls += 1
                if self.calls == 1:
                    return Advice(mode="finish", hypothesis="settled", discriminating_result="none")
                candidate = candidates[-1]
                return Advice(mode="challenge", hypothesis="compare execution", action=candidate.action,
                              discriminating_result="execution would reopen power")
        advisor = Advisor()
        report = await investigate(open_catalog(FIXTURE), "", Scope(), advisor=advisor)
        self.assertEqual(advisor.calls, 2)
        self.assertEqual(report["stop"], "agenda_exhausted")
        idx = next(i for i,a in enumerate(report["audit"]) if a.get("advice",{}).get("mode")=="challenge")
        self.assertEqual(report["audit"][idx]["advice"]["action"], report["audit"][idx+1]["action"])

    def test_independent_justification_survives(self):
        from nr_rca.contracts import Conclusion
        claim = Conclusion(id="x", text="x", level="localized", requires={"a":"1"}, alternatives=({"b":"1"},))
        self.assertEqual(len(claim.supported_by({"a":"1","b":"1"})), 2)
        self.assertEqual(claim.supported_by({"a":"0","b":"1"}), [{"b":"1"}])

    def test_measurement_chart_preserves_signed_values_and_clocks(self):
        from nr_rca.visuals import investigation_figures
        r = {"episode":{"id":"s","sim":"1","cc":"0","frc":101,"sources":["row"],"summary":"anchor"},
             "provenance":{"source":{"fact":"power","measurement":{"clock":"frc","time":101,
                            "unit":"dBm","value":-15.5}}}}
        fig = investigation_figures([r], [])[-1]
        self.assertEqual((fig["kind"],fig["unit"],fig["clock"]), ("measurement","dBm","frc"))
        self.assertEqual(fig["data"], [{"x":101,"y":-15.5,"source":"source"}])

    async def test_discovery_ties_are_order_independent(self):
        raw = json.loads(FIXTURE.read_text())
        base = raw["rows"][0]
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/"snapshot.json"
            for a_rate, b_rate, expected in [(21,29,"b"),(29,29,"a")]:
                rows = [dict(base, subject_id=k, opportunities=100, failures=n)
                        for k,n in [("a",a_rate),("b",b_rate)]]
                for order in (rows, rows[::-1]):
                    path.write_text(json.dumps(dict(raw, rows=order)))
                    found, _ = await open_catalog(path).discover_region("",Scope(),1,2)
                    self.assertEqual(found[0].id, expected)
