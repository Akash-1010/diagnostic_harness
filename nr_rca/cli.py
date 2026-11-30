import argparse
import asyncio
import json

from .catalog import open_catalog
from .contracts import Scope
from .controller import investigate


def main():
    p = argparse.ArgumentParser(description="Diagnose an immutable NR evidence snapshot")
    p.add_argument("snapshot")
    p.add_argument("intent", nargs="?", default="Find episodes of unexplained degradation")
    p.add_argument("--model", help="Pydantic AI model identifier for the existing inference backend")
    p.add_argument("--sim")
    p.add_argument("--cc")
    p.add_argument("--start-ns", type=int)
    p.add_argument("--end-ns", type=int)
    p.add_argument("--max-checks", type=int, default=24)
    p.add_argument("--max-episodes", type=int, default=8)
    p.add_argument("--advisor", action="store_true", help="Enable bounded in-loop independent challenge")
    p.add_argument("--references", help="JSON mapping reference IDs to curated research excerpts")
    p.add_argument("--cg")
    p.add_argument("--start-frc", type=int)
    p.add_argument("--end-frc", type=int)
    p.add_argument("--max-pages", type=int, default=8)
    p.add_argument("--parallelism", type=int, default=1, help="Concurrent checks on distinct episodes")
    p.add_argument("--history", help="Reviewed routing SQLite database")
    p.add_argument("--profile", help="Routing cohort, e.g. NR18-buildA-uplink")
    args = p.parse_args()
    if bool(args.history) != bool(args.profile):
        p.error("--history and --profile are used together")
    adjustments = {}
    if args.history:
        from .learning import RoutingHistory
        adjustments = RoutingHistory(args.history).adjustments(args.profile)
    catalog = open_catalog(args.snapshot)
    planner, workers, interpreter = None, {}, None
    if args.model:
        from .agents import DeepPlanner, DeepEvidenceWorker, DeepInterpreter
        planner = DeepPlanner(args.model)
        interpreter = DeepInterpreter(args.model)
        workers["interpret"] = DeepEvidenceWorker(args.model, catalog)
    advisor = None
    if args.advisor or args.references:
        if not args.model:
            p.error("advisor and references require --model")
        from pathlib import Path
        from .agents import SpecialistReview
        references = json.loads(Path(args.references).read_text()) if args.references else {}
        advisor = SpecialistReview(args.model, references)
    scope = Scope(cg=args.cg, start_frc=args.start_frc, end_frc=args.end_frc, sim=args.sim, cc=args.cc, start_ns=args.start_ns, end_ns=args.end_ns)
    report = asyncio.run(investigate(catalog, args.intent, scope, planner=planner, workers=workers,
                                     max_checks=args.max_checks, max_episodes=args.max_episodes,
                                     parallelism=args.parallelism, advisor=advisor, max_pages=args.max_pages, priority_adjustments=adjustments, interpreter=interpreter))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
