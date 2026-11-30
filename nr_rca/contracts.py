"""All IDs, rules and citations are scoped to one immutable backend snapshot."""
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Scope(Record):
    cg: str | None = None
    start_frc: int | None = None
    end_frc: int | None = None
    start_ns: int | None = None
    end_ns: int | None = None
    sim: str | None = None
    cc: str | None = None

    @model_validator(mode="after")
    def valid_window(self):
        if self.start_frc is not None and self.end_frc is not None and self.start_frc >= self.end_frc:
            raise ValueError("invalid FRC interval")
        if self.start_ns is not None and self.end_ns is not None and self.start_ns >= self.end_ns:
            raise ValueError("scope must be a nonempty half-open interval")
        return self


class Episode(Record):
    id: str
    summary: str
    time_ns: int | None = None
    frc: int | None = None
    cg: str | None = None

    @model_validator(mode="after")
    def one_clock(self):
        if (self.time_ns is None) == (self.frc is None):
            raise ValueError("episode needs exactly one clock")
        return self
    sim: str
    cc: str
    signals: tuple[str, ...]
    severity: int = Field(ge=0, le=10)
    sources: tuple[str, ...] = Field(min_length=1)


class Check(Record):
    id: str
    question: str
    requires: dict[str, str] = Field(default_factory=dict)
    produces: tuple[str, ...] = Field(min_length=1)
    priority: int = Field(default=0, ge=0, le=100)
    worker: str = "catalog"


class Measurement(Record):
    value: float = Field(allow_inf_nan=False)
    unit: str = Field(min_length=1)
    time: int
    clock: Literal["frc", "ns"]


class Observation(Record):
    key: str
    value: str
    source: str = Field(min_length=1)
    # A catalog-authorized revision of the same fact on the same occasion.
    supersedes: tuple[str, ...] = ()
    derived_from: tuple[str, ...] = ()
    observation_point: str | None = None
    verification_state: str | None = None
    measurement: Measurement | None = None


class Finding(Record):
    episode: str
    check: str
    observations: tuple[Observation, ...] = Field(max_length=32)


class Conclusion(Record):
    id: str
    text: str
    level: Literal["localized", "supported"]
    requires: dict[str, str] = Field(min_length=1)
    alternatives: tuple[dict[str, str], ...] = ()

    @model_validator(mode="after")
    def valid_grounds(self):
        if any(not ground for ground in self.alternatives):
            raise ValueError("empty alternative justification")
        return self

    def grounds(self):
        return (self.requires, *self.alternatives)

    def supported_by(self, known):
        return [ground for ground in self.grounds() if all(known.get(k) == v for k,v in ground.items())]

    # Inputs, including any tests of competing explanations, must be curated.


class Catalog(Protocol):
    snapshot: str
    checks: tuple[Check, ...]
    conclusions: tuple[Conclusion, ...]

    async def discover(self, intent: str, scope: Scope, limit: int) -> list[Episode]: ...
    async def run(self, episode: Episode, check: Check) -> Finding: ...
    async def verify(self, episode: Episode, finding: Finding) -> bool:
        """Verify scope, source, semantics and revision authority against this snapshot."""
        ...


class Action(Record):
    target: str | None = None
    episode: str
    check: str


class Choice(Record):
    action: Action


class Candidate(Record):
    inspected_subjects: tuple[dict, ...] = ()
    supporting_subjects: tuple[dict, ...] = ()
    tests_predictions: dict[str, dict[str, str]] = Field(default_factory=dict)
    action: Action
    question: str
    episode_summary: str
    known: dict[str, str]
    conflicts: list[str]


class Planner(Protocol):
    async def choose(self, intent: str, candidates: list[Candidate]) -> Action: ...


class Hypothesis(Record):
    explanation: str = Field(max_length=600)
    supporting_facts: tuple[str, ...] = Field(min_length=1, max_length=8)
    counterevidence_facts: tuple[str, ...] = Field(max_length=8)
    distinguishing_observation: str = Field(max_length=500)


class Interpretation(Record):
    hypotheses: tuple[Hypothesis, ...] = Field(max_length=3)


class Advice(Record):
    mode: Literal["investigate", "challenge", "finish"]
    hypothesis: str = Field(min_length=1, max_length=600)
    discriminating_result: str = Field(min_length=1, max_length=600)
    action: Action | None = None
    references: tuple[str, ...] = ()
