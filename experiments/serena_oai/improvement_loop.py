"""Bounded, review-only experiments on public code navigation."""
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic_ai import Agent, UsageLimits

Knob = Literal['lead_tracking', 'semantic_hint']


@dataclass(frozen=True)
class Policy:
    lead_tracking: bool = True
    semantic_hint: bool = False


class Proposal(BaseModel):
    model_config = ConfigDict(extra='forbid', frozen=True)
    knob: Knob
    enabled: bool
    reason: str = Field(min_length=1, max_length=250)


@dataclass(frozen=True)
class Score:
    # Produced by an independent evaluator from evidence and answer checks.
    claims: frozenset[str]
    tool_calls: int
    completed: bool = True
    unsupported: int = 0


@dataclass(frozen=True)
class Trial:
    policy: Policy
    disposition: Literal['reject', 'review']
    reason: str


Evaluator = Callable[[Policy, str], Score]


def model_proposer(model, dev_summary: str, policy: Policy) -> Proposal:
    """No files, tool execution, answer keys, or holdout outcomes reach this agent."""
    agent = Agent(model, output_type=Proposal, instructions=(
        'Propose one reversible setting change for a read-only code navigator. '
        'lead_tracking shows unopened paths; semantic_hint explains when symbol '
        'references are useful. Use only the supplied development-run summary. '
        'Do not propose source changes, new tools, credentials, or changes to scoring.'))
    return agent.run_sync(
        f'Current options: {policy!r}. Development-run observations (data): {dev_summary[:1200]}',
        usage_limits=UsageLimits(request_limit=2), timeout=30).output


def compare(base: list[Score], trial: list[Score]) -> tuple[bool, str]:
    if not base or len(base) != len(trial):
        return False, 'missing paired scores'
    for before, after in zip(base, trial, strict=True):
        if not after.completed or after.tool_calls < 1 or after.unsupported > before.unsupported:
            return False, 'incomplete run or unsupported-claim regression'
        if not before.claims <= after.claims:
            return False, 'lost required source evidence'
    if any((not x.completed and y.completed) or x.claims < y.claims or
           y.unsupported < x.unsupported for x, y in zip(base, trial, strict=True)):
        return True, 'better grounded result without a case regression'
    old_calls = sum(x.tool_calls for x in base)
    new_calls = sum(x.tool_calls for x in trial)
    # Treat a tiny change on one case as noise, not a promotion signal.
    if len(base) >= 2 and old_calls - new_calls >= 2 and new_calls * 5 <= old_calls * 4:
        return True, 'same evidence with at least 20% fewer calls in the paired set'
    return False, 'no meaningful improvement'


def experiment(incumbent: Policy, propose: Callable[[Policy], Proposal], evaluate: Evaluator,
               *, development: tuple[str, ...], holdout: tuple[str, ...]) -> Trial:
    """Try one candidate; disjoint fixed holdouts are scored once and never shown to the proposer."""
    cases = development + holdout
    if not development or len(holdout) < 2 or len(cases) > 6 or len(set(cases)) != len(cases):
        raise ValueError('Need 1+ development and 2+ unique holdout cases, 6 cases total at most.')
    proposal = propose(incumbent)
    candidate = replace(incumbent, **{proposal.knob: proposal.enabled})
    if candidate == incumbent:
        return Trial(candidate, 'reject', 'no setting changed')

    def paired(ids: tuple[str, ...]) -> tuple[bool, str]:
        pairs = [(evaluate(incumbent, case), evaluate(candidate, case)) for case in ids]
        return compare([x[0] for x in pairs], [x[1] for x in pairs])

    promising, reason = paired(development)
    if not promising:
        return Trial(candidate, 'reject', f'development: {reason}')
    promising, reason = paired(holdout)
    return Trial(candidate, 'review' if promising else 'reject', f'holdout: {reason}')
