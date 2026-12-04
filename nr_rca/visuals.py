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
        points.append({**identity, "x": episode.get("frc") if episode.get("frc") is not None else episode["time_ns"], "label": episode["summary"],
                       "sources": list(episode["sources"])})
        bars.append({**identity, "value": attempts[episode["id"]]})
    if not points:
        return []
    figures = [
        {"kind": "timeline", "title": "Investigated episodes", "unit": "FRC" if episodes[0]["episode"].get("frc") is not None else "ns",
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
    series = {}
    for result in episodes:
        episode = result["episode"]
        for source, info in result.get("provenance", {}).items():
            sample = info.get("measurement")
            if sample:
                key = (info["fact"], sample["unit"], sample["clock"], episode["sim"],
                       episode.get("cg"), episode["cc"])
                series.setdefault(key, []).append({"x":sample["time"], "y":sample["value"], "source":source})
    for (fact, unit, clock, sim, cg, cc), samples in series.items():
        figures.append({"kind":"measurement", "title":f"{fact} · SIM {sim} / CG {cg} / CC {cc}",
                        "unit":unit, "clock":clock, "description":"Verified observations",
                        "data":sorted(samples, key=lambda point:point["x"])})
    return figures
