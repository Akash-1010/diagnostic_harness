"""Discovery only. Source counts are public; ordering, selectors, FRC and threshold are test metadata."""
import json
import tempfile
import unittest
from pathlib import Path

from nr_rca.catalog import open_catalog
from nr_rca.contracts import Scope
from nr_rca.controller import investigate

RA = "https://github.com/srsran/srsRAN_Project/discussions/1292"
BLER = "https://github.com/srsran/srsRAN_Project/issues/1391"


class PublicIncidentDiscovery(unittest.IsolatedAsyncioTestCase):
    async def replay(self, source, family, counts, pages):
        # Each pair is (successful, unsuccessful). Use opaque IDs and a broad intent.
        rows = [dict(subject_id=f"s{i}", family=family, sim="1", cg="0", cc="0", frc=i,
                     opportunities=ok+nok, failures=nok, baseline_rate=0.10,
                     citation=source) for i,(ok,nok) in enumerate(counts)]
        data = dict(format="region-replay-v1", snapshot="public-counts", page_size=1,
                    provider=dict(session_id="test", capture_fingerprint="synthetic-layout"),
                    rows=rows, records=[], checks=[], conclusions=[])
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/"region.json"
            path.write_text(json.dumps(data))
            return await investigate(open_catalog(path), "What warrants inspection?", Scope(),
                                     max_pages=pages, max_episodes=1)

    async def test_msg3_failed_attempt_is_discoverable_after_successful_control(self):
        # Discussion 1292 shows one successful and one unsuccessful Msg3 example.
        first = await self.replay(RA,"msg3",[(1,0),(0,1)],1)
        self.assertTrue(first["discovery_truncated"])
        self.assertEqual(first["episodes"], [])
        full = await self.replay(RA,"msg3",[(1,0),(0,1)],2)
        candidate, = full["episodes"]
        self.assertEqual(candidate["episode"]["id"], "s1")
        self.assertEqual(candidate["episode"]["sources"], (RA,))
        self.assertEqual(candidate["claims"], [])

    async def test_highest_ul_error_window_outranks_earlier_milder_one(self):
        # Experiment 1 UL ok/nok pairs, deliberately reordered for the paging challenge.
        counts = [(50,0),(50,7),(31,30)]
        first = await self.replay(BLER,"pusch",counts,1)
        self.assertEqual(first["episodes"], [])
        partial = await self.replay(BLER,"pusch",counts,2)
        self.assertEqual(partial["episodes"][0]["episode"]["id"], "s1")
        full = await self.replay(BLER,"pusch",counts,3)
        candidate, = full["episodes"]
        self.assertEqual(candidate["episode"]["id"], "s2")
        self.assertEqual(candidate["episode"]["sources"], (BLER,))
        self.assertEqual(candidate["claims"], [])
