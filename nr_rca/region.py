"""Portable replay of paged, governed region measurements in native FRC."""
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator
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
    attempt: str | None = None
    cohort: str | None = None
    label: str | None = None
    opportunities: int | None = Field(default=None, gt=0)
    failures: int | None = Field(default=None, ge=0)
    baseline_rate: float | None = Field(default=None, ge=0, le=1)

    @model_validator(mode="after")
    def validate_counter(self):
        fields = (self.opportunities, self.failures, self.baseline_rate)
        if any(value is not None for value in fields):
            if None in fields or self.failures > self.opportunities:
                raise ValueError("invalid discovery counter")
        return self


def supporting_records(anchor, visible, limit, *, unresolved=None):
    """Select distinct families on the same attempt and one matched control."""
    if limit == 0:
        return []
    related = []
    controls = []
    for row in visible:
        if row is anchor or not row.subject_id:
            continue
        if (row.sim, row.cg, row.cc) != (anchor.sim, anchor.cg, anchor.cc):
            continue
        distance = abs(row.frc - anchor.frc)
        if anchor.attempt and row.attempt == anchor.attempt:
            related.append((distance, row))
        elif (anchor.attempt and row.attempt and anchor.cohort and row.cohort == anchor.cohort and row.family == anchor.family
              and row.failures == 0 and row.attempt != anchor.attempt):
            controls.append((distance, row))
        elif unresolved is not None and (not anchor.attempt or not row.attempt):
            unresolved.add(row.family)
    key = lambda entry: (entry[0], entry[1].subject_id)
    families = set()
    selected = []
    for _, row in sorted(related, key=key):
        if row.family not in families:
            families.add(row.family)
            selected.append(("same_attempt", row))
    if controls:
        control = min(controls, key=key)[1]
        selected.insert(min(1, len(selected)), ("successful_comparison", control))
    return [{"relation": relation, "subject_id": row.subject_id, "family": row.family,
             "frc": row.frc, "citation": row.citation, "label": row.label}
            for relation, row in selected[:limit]]


class Region(Record):
    format: Literal["region-replay-v1"]
    snapshot: str
    provider: ProviderInfo
    rows: tuple[Row, ...]
    records: tuple[Finding, ...]
    checks: tuple[Check, ...]
    conclusions: tuple[Conclusion, ...]
    support_limit: int = Field(default=3, ge=0, le=32)
    page_size: int = Field(gt=0, le=1000)


class RegionCatalog:
    def __init__(self, path):
        data = Region.model_validate_json(Path(path).read_bytes())
        self.snapshot, self.provider = data.snapshot, data.provider
        self.support_limit = data.support_limit
        self.rows, self.page_size = data.rows, data.page_size
        self.checks, self.conclusions = data.checks, data.conclusions
        self.records = {(r.episode, r.check): r for r in data.records}
        ids = [r.subject_id for r in self.rows if r.subject_id is not None]
        self.by_subject = {r.subject_id: r for r in self.rows if r.subject_id}
        if len(ids) != len(set(ids)) or len(self.records) != len(data.records):
            raise ValueError("ambiguous subject or finding within snapshot")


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
            if r.opportunities is None:
                continue
            rate = r.failures / r.opportunities
            if rate <= r.baseline_rate:
                continue
            if not r.subject_id or "inspect" not in self.provider.operations:
                unavailable += 1
                continue
            episode = Episode(id=r.subject_id, summary=f"{r.family}: {r.failures}/{r.opportunities} failures",
                              frc=r.frc, sim=r.sim, cg=r.cg, cc=r.cc, signals=(r.family,),
                              severity=round(10*(rate-r.baseline_rate)), sources=(r.citation,))
            candidates.append((rate - r.baseline_rate, episode))
        candidates.sort(key=lambda entry: (-entry[0], entry[1].frc, entry[1].id))
        selected = [episode for _, episode in candidates[:limit]]
        anchors = {row.subject_id: row for row in seen}
        support = {}
        attribution_gaps = {}
        for episode in selected:
            unresolved = set()
            support[episode.id] = supporting_records(
                anchors[episode.id], seen, self.support_limit, unresolved=unresolved
            )
            if unresolved:
                attribution_gaps[episode.id] = (
                    "Attempt association unresolved for visible " + ", ".join(sorted(unresolved))
                    + " records. A shared provider attempt key or authoritative mapping is required."
                )
        return selected, {"attribution_gaps": attribution_gaps, "supporting_records":support,"scanned":len(seen),"total":len(rows),"complete":len(seen)==len(rows),
                                    "missing_selectors_or_inspection":unavailable,
                                    "provider":self.provider.model_dump()}

    async def inspect_support(self, episode, target):
        """Read the selected replay row; the controller enforces the visible allowlist."""
        row = self.by_subject[target]
        if (row.sim, row.cg, row.cc) != (episode.sim, episode.cg, episode.cc):
            raise ValueError("support outside episode scope")
        return row.model_dump(exclude_none=True)

    async def run(self, episode, check):
        return self.records.get((episode.id,check.id), Finding(episode=episode.id,check=check.id,observations=()))

    async def verify(self, episode, finding):
        trusted = self.records.get((episode.id,finding.check))
        return all(trusted and o in trusted.observations for o in finding.observations)
