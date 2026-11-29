"""All IDs, rules and citations are scoped to one immutable backend snapshot."""
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Scope(Record):
    start_ns: int | None = None
    end_ns: int | None = None
    sim: str | None = None
    cc: str | None = None

    @model_validator(mode="after")
    def valid_window(self):
        if self.start_ns is not None and self.end_ns is not None and self.start_ns >= self.end_ns:
            raise ValueError("scope must be a nonempty half-open interval")
        return self


class Episode(Record):
    id: str
    summary: str
    time_ns: int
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


class Observation(Record):
    key: str
    value: str
    source: str = Field(min_length=1)
    # A catalog-authorized revision of the same fact on the same occasion.
    supersedes: tuple[str, ...] = ()


class Finding(Record):
    episode: str
    check: str
    observations: tuple[Observation, ...] = Field(max_length=32)


class Conclusion(Record):
    id: str
    text: str
    level: Literal["localized", "supported"]
    requires: dict[str, str] = Field(min_length=1)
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
    episode: str
    check: str


class Choice(Record):
    action: Action


class Candidate(Record):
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
