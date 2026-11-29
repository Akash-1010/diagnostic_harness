import asyncio
from pathlib import Path
from unittest import IsolatedAsyncioTestCase

from nr_rca.catalog import JsonCatalog
from nr_rca.contracts import Scope
from nr_rca.controller import investigate


class ParallelInvestigation(IsolatedAsyncioTestCase):
    async def test_parallel_episodes_preserve_budget_and_evidence(self):
        catalog = JsonCatalog(Path(__file__).resolve().parents[1] / "examples/uplink.json")
        active = set()
        overlap = []
        async def worker(episode, check):
            self.assertNotIn(episode.id, active)
            active.add(episode.id)
            overlap.append(len(active))
            await asyncio.sleep(0)
            active.remove(episode.id)
            return await catalog.run(episode, check)

        async def run(limit):
            return await investigate(catalog, "find the issue", Scope(), workers={"catalog": worker},
                                     max_checks=limit, parallelism=4)

        limited = await run(3)
        self.assertEqual(len(limited["audit"]), 3)
        self.assertEqual(max(overlap), 2)
        parallel = await run(24)
        serial = await investigate(catalog, "find the issue", Scope())
        self.assertEqual(parallel["episodes"], serial["episodes"])
