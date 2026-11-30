"""Portable replay of paged, governed region measurements in native FRC."""
from pathlib import Path
from typing import Literal

from pydantic import Field
from .contracts import Check, Conclusion, Episode, Finding, Record, Scope


class ProviderInfo(Record):
    session_id: str
    capture_fingerprint: str
    clock: Literal["frc"] = "frc"
    operations: tuple[Literal["page", "inspect"], ...] = ("page", "inspect")


class Row(Record):
    subject_id: str | None = None
    family: str
    sim: str
    cg: str
    cc: str
    frc: int
    citation: str
    opportunities: int = Field(gt=0)
    failures: int = Field(ge=0)
    baseline_rate: float = Field(ge=0, le=1)


class Region(Record):
    format: Literal["region-replay-v1"]
    snapshot: str
    provider: ProviderInfo
    rows: tuple[Row, ...]
    records: tuple[Finding, ...]
    checks: tuple[Check, ...]
    conclusions: tuple[Conclusion, ...]
    page_size: int = Field(gt=0, le=1000)


class RegionCatalog:
    def __init__(self, path):
        data = Region.model_validate_json(Path(path).read_bytes())
        self.snapshot, self.provider = data.snapshot, data.provider
        self.rows, self.page_size = data.rows, data.page_size
        self.checks, self.conclusions = data.checks, data.conclusions
        self.records = {(r.episode, r.check): r for r in data.records}
        ids = [r.subject_id for r in self.rows if r.subject_id is not None]
        if len(ids) != len(set(ids)) or len(self.records) != len(data.records):
            raise ValueError("ambiguous subject or finding within snapshot")
        if any(r.failures > r.opportunities for r in self.rows):
            raise ValueError("failure count exceeds opportunities")

    async def discover_region(self, intent, scope: Scope, limit, max_pages):
        if scope.start_ns is not None or scope.end_ns is not None:
            raise ValueError("FRC replay requires native FRC bounds")
        rows = [r for r in self.rows if all(getattr(scope,k) in (None,getattr(r,k)) for k in ("sim","cg","cc"))
                and (scope.start_frc is None or r.frc >= scope.start_frc)
                and (scope.end_frc is None or r.frc < scope.end_frc)]
        seen = rows[:max_pages * self.page_size]
        candidates = []
        unavailable = 0
        for r in seen:
            rate = r.failures / r.opportunities
            if rate <= r.baseline_rate:
                continue
            if not r.subject_id or "inspect" not in self.provider.operations:
                unavailable += 1
                continue
            episode = Episode(id=r.subject_id, summary=f"{r.family}: {r.failures}/{r.opportunities} failures",
                              frc=r.frc, sim=r.sim, cg=r.cg, cc=r.cc, signals=(r.family,),
                              severity=round(10*(rate-r.baseline_rate)), sources=(r.citation,))
            candidates.append(episode)
        candidates.sort(key=lambda e: -e.severity)
        return candidates[:limit], {"scanned":len(seen),"total":len(rows),"complete":len(seen)==len(rows),
                                    "missing_selectors_or_inspection":unavailable,
                                    "provider":self.provider.model_dump()}

    async def run(self, episode, check):
        return self.records.get((episode.id,check.id), Finding(episode=episode.id,check=check.id,observations=()))

    async def verify(self, episode, finding):
        trusted = self.records.get((episode.id,finding.check))
        return all(trusted and o in trusted.observations for o in finding.observations)
