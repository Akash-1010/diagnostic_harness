"""Narrow normative check for UL-SCH only, TS 38.321 v18.5.0 section 5.14."""
from typing import Literal
from .contracts import Record


class GapContext(Record):
    episode: str
    # Governed composite citation covering activation, scope, timing, and traffic role.
    source: str
    spec_version: str
    activated: bool | None
    applies_to_cell: bool | None
    occasion_in_gap: bool | None
    role: Literal["ordinary_ul_sch", "msg3", "msga_payload", "other", "unknown"]


def gap_constraint(ctx: GapContext) -> str:
    if ctx.spec_version != "38.321-v18.5.0":
        return "unknown"
    if ctx.role in {"other", "unknown"}:
        return "unknown"
    inputs = (ctx.activated, ctx.applies_to_cell, ctx.occasion_in_gap)
    if False in inputs:
        return "no_gap_bar"
    if None in inputs:
        return "unknown"
    if ctx.role in {"msg3", "msga_payload"}:
        return "evaluate_ra_exception"
    return "gap_suppresses"
