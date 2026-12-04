"""Portable snapshot adapter for integration tests and small exported episodes."""
import re
from pathlib import Path
from .contracts import Check, Conclusion, Episode, Finding, Observation, Record, Scope
from .radio import GapContext, gap_constraint
from .controller import in_scope


class Snapshot(Record):
    snapshot: str
    episodes: tuple[Episode, ...]
    checks: tuple[Check, ...]
    conclusions: tuple[Conclusion, ...]
    records: tuple[Finding, ...]
    gap_contexts: tuple[GapContext, ...] = ()


class JsonCatalog:
    def __init__(self, path: str | Path):
        data = Snapshot.model_validate_json(Path(path).read_bytes())
        self.snapshot = data.snapshot
        self.checks = data.checks
        self.conclusions = data.conclusions
        self.episodes = data.episodes
        self.records = {(f.episode, f.check): f for f in data.records}
        if len(self.records) != len(data.records):
            raise ValueError("duplicate occasion/check result")

        for ctx in data.gap_contexts:
            key = (ctx.episode, "gap")
            if key in self.records:
                raise ValueError("duplicate gap evidence")
            fact = Observation(key="gap_constraint", value=gap_constraint(ctx), source=ctx.source)
            self.records[key] = Finding(episode=ctx.episode, check="gap", observations=(fact,))

    async def discover(self, intent: str, scope: Scope, limit: int):
        words = set(re.findall(r"[a-z0-9]+", intent.lower()))

        def rank(e):
            relevance = len(words.intersection(re.findall(r"[a-z0-9]+", " ".join(e.signals).lower())))
            return (-relevance, -e.severity, e.time_ns, e.id)

        return sorted((e for e in self.episodes if in_scope(e, scope)), key=rank)[:limit]

    async def run(self, episode: Episode, check: Check):
        return self.records.get((episode.id, check.id),
                                Finding(episode=episode.id, check=check.id, observations=()))

    async def verify(self, episode: Episode, finding: Finding):
        trusted = self.records.get((episode.id, finding.check))
        return all(trusted and obs in trusted.observations for obs in finding.observations)


def open_catalog(path):
    import json
    from .region import RegionCatalog
    if json.loads(Path(path).read_bytes()).get("format") == "region-replay-v1":
        return RegionCatalog(path)
    return JsonCatalog(path)
