"""Evidence-linked output figures derived from a completed investigation."""
from collections import Counter


def investigation_figures(episodes, audit):
    attempts = Counter()
    for entry in audit:
        if "action" in entry:
            attempts[entry["action"]["episode"]] += 1
    points, bars = [], []
    for result in episodes:
        episode = result["episode"]
        identity = {"episode": episode["id"], "sim": episode["sim"], "cc": episode["cc"]}
        points.append({**identity, "x": episode["time_ns"], "label": episode["summary"],
                       "sources": list(episode["sources"])})
        bars.append({**identity, "value": attempts[episode["id"]]})
    if not points:
        return []
    figures = [
        {"kind": "timeline", "title": "Investigated episodes", "unit": "ns",
         "description": "Episode anchors in the snapshot clock.", "data": points},
        {"kind": "bar", "title": "Checks attempted", "unit": "checks",
         "description": "Investigation effort by episode, including unsuccessful checks.", "data": bars},
    ]

    for result in episodes:
        edges = [{"source": source, "finding": claim["text"], "level": claim["level"]}
                 for claim in result.get("claims", ()) for source in claim["sources"]]
        if edges:
            figures.append({"kind": "evidence_graph", "title": "Evidence for " + result["episode"]["id"],
                            "description": "Each connection links a finding to a cited source.", "data": edges})
    return figures
