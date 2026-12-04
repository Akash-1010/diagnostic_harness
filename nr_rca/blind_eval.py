"""Blind Msg3 retrieval experiment; the answer key is used only after each run."""
import argparse
import asyncio
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from pydantic_ai.models.wrapper import WrapperModel

from .agents import DeepPlanner, InvestigationAdvisor
from .catalog import open_catalog
from .contracts import Scope
from .controller import investigate
from .evaluate import ReplayChallenger, score


class Meter(WrapperModel):
    def __init__(self, model):
        super().__init__(model)
        self.calls = self.tokens = 0
        self.priced = True
        self.usd = 0.0

    async def request(self, messages, model_settings, model_request_parameters):
        self.calls += 1
        try:
            response = await super().request(messages, model_settings, model_request_parameters)
        except Exception:
            self.priced = False
            raise
        self.tokens += response.usage.total_tokens
        try:
            self.usd += float(response.cost().total_price)
        except (LookupError, ValueError, AssertionError):
            self.priced = False
        return response


def path_metrics(report, truth, withheld):
    actions = [a for a in report["audit"] if "action" in a]
    path = [(index, a["inspection"]["subject_id"]) for index, a in enumerate(actions, 1)
            if "inspection" in a]
    visited = {handle for _, handle in path}
    paths = truth["acceptable_paths"]
    relevant = {handle for route in paths for handle in route}
    return {
        **score(report, truth["claims"]),
        "first_relevant_check": next((i for i,h in path if h in relevant), None),
        "completed_evidence_path": any(set(route) <= visited for route in paths),
        "wrong_attempt_inspections": sorted(visited.intersection(truth["wrong_attempt"])),
        "withheld_handle_inspected": withheld and truth["withhold"] in visited,
        "attribution_gap_reported": truth["anchor"] in report["coverage"]["attribution_gaps"],
    }


async def experiment(snapshot, truth, model=None):
    raw = json.loads(snapshot.read_text())
    runs = []
    with TemporaryDirectory() as directory:
        fixture = Path(directory) / "region.json"
        for reverse in (False, True):
            for withheld in (False, True):
                rows = [dict(r) for r in raw["rows"]]
                if reverse:
                    rows.reverse()
                if withheld:
                    for row in rows:
                        if row["subject_id"] == truth["withhold"]:
                            row.pop("attempt")
                fixture.write_text(json.dumps(dict(raw, rows=rows)))
                for intent in ("What happened in this region?", "Could TX power explain this?"):
                    for budget in (1, 2, 4):
                        for challenge in (False, True):
                            meter = Meter(model) if model is not None else None
                            planner = DeepPlanner(meter) if meter else None
                            advisor = None
                            if challenge:
                                advisor = InvestigationAdvisor(meter) if meter else ReplayChallenger()
                            report = await investigate(open_catalog(fixture), intent, Scope(), planner=planner,
                                                       advisor=advisor, max_checks=budget)
                            runs.append(dict(reverse=reverse, withheld=withheld, intent=intent, budget=budget,
                                             challenger=challenge, requests=meter.calls if meter else 0,
                                             tokens=meter.tokens if meter else 0,
                                             estimated_usd=meter.usd if meter and meter.priced else None,
                                             **path_metrics(report, truth, withheld)))
    return runs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("truth", type=Path)
    parser.add_argument("--model", help="Configured Pydantic AI provider:model")
    args = parser.parse_args()
    runs = asyncio.run(experiment(args.snapshot, json.loads(args.truth.read_text()), args.model))
    print(json.dumps({"model": args.model or "offline scheduling control", "runs": runs}, indent=2))


if __name__ == "__main__":
    main()
