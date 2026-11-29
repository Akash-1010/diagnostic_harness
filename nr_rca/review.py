import argparse
import json
from pathlib import Path
from .learning import RoutingHistory


def main():
    p = argparse.ArgumentParser(description="Record an engineer's review of a completed check")
    for arg in ("database", "profile", "report", "episode", "check"):
        p.add_argument(arg)
    p.add_argument("utility", choices=["useful", "incidental"])
    args = p.parse_args()
    RoutingHistory(args.database).review(json.loads(Path(args.report).read_text()), args.profile,
                                         args.episode, args.check, args.utility == "useful")
