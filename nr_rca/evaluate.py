"""Paired replay evaluator. Ground truth is read by the scorer only."""
import argparse
import asyncio
import json
from pathlib import Path

from .catalog import open_catalog
from .contracts import Advice, Scope
from .controller import investigate


class ReplayChallenger:
    """Budget stress-test double. Exercises delegation without inference credentials."""
    async def review(self, intent, candidates):
        return Advice(mode="challenge", action=candidates[-1].action,
                      hypothesis="Exercise an alternative eligible check",
                      discriminating_result="Compare the resulting claim set at the same budget")


def score(report, expected):
    actual = {e["episode"]["id"]: {claim["rule"] for claim in e["claims"]}
              for e in report["episodes"]}
    expected_pairs = {(episode, rule) for episode, rules in expected.items() for rule in rules}
    actual_pairs = {(episode, rule) for episode, rules in actual.items() for rule in rules}
    return {
        "missing_episodes": sorted(expected.keys() - actual.keys()),
        "unexpected_episodes": sorted(actual.keys() - expected.keys()),
        "missing_claims": sorted(expected_pairs - actual_pairs),
        "unexpected_claims": sorted(actual_pairs - expected_pairs),
        "checks": sum("action" in entry for entry in report["audit"]),
        "advisor_calls": sum("advice" in entry or "advisor_error" in entry for entry in report["audit"]),
        "fallbacks_or_errors": sum(any(key in entry for key in ("error", "advisor_error", "planner_fallback"))
                                  for entry in report["audit"]),
        "stop": report["stop"],
    }


async def evaluate(snapshot, truth, intent, budgets, model=None):
    output = []
    for budget in budgets:
        for challenge in (False, True):
            catalog = open_catalog(snapshot)
            planner = advisor = None
            if model:
                from .agents import DeepPlanner, InvestigationAdvisor
                planner = DeepPlanner(model)
                advisor = InvestigationAdvisor(model) if challenge else None
            elif challenge:
                advisor = ReplayChallenger()
            report = await investigate(catalog, intent, Scope(), max_checks=budget,
                                       planner=planner, advisor=advisor)
            output.append({"budget": budget, "mode": "challenger" if challenge else "baseline",
                           **score(report, truth)})
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("truth", type=Path, help="JSON mapping subject IDs to expected claim rule IDs")
    parser.add_argument("--budget", type=int, nargs="+", default=[4, 8, 16])
    parser.add_argument("--intent", default="What happened?")
    parser.add_argument("--model", help="Use the same configured model for both arms")
    args = parser.parse_args()
    truth = json.loads(args.truth.read_text())
    if not isinstance(truth, dict) or not all(isinstance(v, list) and all(isinstance(x, str) for x in v)
                                              for v in truth.values()):
        parser.error("truth must map subject IDs to lists of claim IDs")
    runs = asyncio.run(evaluate(args.snapshot, truth, args.intent, args.budget, args.model))
    print(json.dumps({"inference": args.model or "offline test double", "runs": runs}, indent=2))


if __name__ == "__main__":
    main()
