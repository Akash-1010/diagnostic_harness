"""The host owns the agenda. Workers cannot spawn work or finalize an RCA."""
import asyncio
from collections import defaultdict
from collections.abc import Awaitable, Callable
from graphlib import TopologicalSorter

from .visuals import investigation_figures
from .contracts import Action, Candidate, Catalog, Check, Episode, Finding, Planner, Scope

Worker = Callable[[Episode, Check], Awaitable[Finding]]


def in_scope(e: Episode, s: Scope) -> bool:
    return ((s.start_ns is None or (e.time_ns is not None and e.time_ns >= s.start_ns))
            and (s.end_ns is None or (e.time_ns is not None and e.time_ns < s.end_ns))
            and (s.cg is None or e.cg == s.cg)
            and (s.start_frc is None or (e.frc is not None and e.frc >= s.start_frc))
            and (s.end_frc is None or (e.frc is not None and e.frc < s.end_frc))
            and (s.sim is None or e.sim == s.sim) and (s.cc is None or e.cc == s.cc))


def ordered_checks(checks):
    by_id = {c.id: c for c in checks}
    if len(by_id) != len(checks):
        raise ValueError("duplicate check ID")
    producers = defaultdict(set)
    for c in checks:
        for key in c.produces:
            producers[key].add(c.id)
    graph = {}
    for c in checks:
        if missing := c.requires.keys() - producers.keys():
            raise ValueError(f"{c.id} requires unregistered facts {missing}")
        graph[c.id] = set().union(*(producers[k] for k in c.requires))
    return [by_id[k] for k in TopologicalSorter(graph).static_order()]


def resolve(observations):
    retired = {source for o in observations for source in o.supersedes}
    active = [o for o in observations if o.source not in retired]
    values = {o.value for o in active}
    return (next(iter(values)) if len(values) == 1 else None,
            tuple(sorted({o.source for o in active})))


def view(episode, checks, results):
    facts = defaultdict(list)
    eligible = {}
    for c in checks:
        basis = []
        for key, expected in sorted(c.requires.items()):
            value, sources = resolve(facts[key])
            if value != expected:
                break
            basis.append((key, sources))
        else:
            ticket = (episode.id, c.id, tuple(basis))
            eligible[c.id] = ticket
            finding = results.get(ticket)
            if finding:
                for observation in finding.observations:
                    facts[observation.key].append(observation)
    resolved = {k: resolve(obs) for k, obs in facts.items() if obs}
    known = {k: v for k, (v, _) in resolved.items() if v is not None}
    conflicts = sorted(k for k, (v, _) in resolved.items() if v is None)
    return eligible, known, conflicts, resolved


async def investigate(catalog: Catalog, intent: str, scope: Scope, *, planner: Planner | None = None,
                      workers: dict[str, Worker] | None = None, max_checks=24, max_episodes=8,
                      timeout_s=20, deadline_s=180, priority_adjustments=None, interpreter=None, parallelism=1, on_event=None, max_pages=8, advisor=None, max_advice=2):
    if min(max_checks, max_episodes, timeout_s, deadline_s, parallelism, max_pages) <= 0:
        raise ValueError("limits must be positive")
    checks = ordered_checks(catalog.checks)
    by_id = {c.id: c for c in checks}
    workers = {"catalog": catalog.run, **(workers or {})}
    if missing := {c.worker for c in checks} - workers.keys():
        raise ValueError(f"unregistered workers {missing}")
    clock = asyncio.get_running_loop().time
    end = clock() + deadline_s

    async def bounded(fn, *args):
        async with asyncio.timeout(max(0, min(timeout_s, end - clock()))):
            return await fn(*args)

    coverage = {"complete": None}
    if hasattr(catalog, "discover_region"):
        found, coverage = await bounded(catalog.discover_region, intent, scope, max_episodes + 1, max_pages)
    else:
        found = await bounded(catalog.discover, intent, scope, max_episodes + 1)
    episodes = [e for e in found if in_scope(e, scope)][:max_episodes]
    by_episode = {e.id: e for e in episodes}
    if len(by_episode) != len(episodes):
        raise ValueError("ambiguous episode ID")
    attempted, results, audit = set(), {}, []
    visits = defaultdict(int)
    inspected = defaultdict(list)
    support_check = "inspect_support"
    if hasattr(catalog, support_check) and support_check in by_id:
        raise ValueError("inspect_support is reserved for subject inspection")
    async def execute(chosen, ticket):
        action = chosen.action
        e = by_episode[action.episode]
        attempted.add(ticket)
        visits[e.id] += 1
        entry = {"action": action.model_dump(exclude_none=True), "basis": ticket[2]}
        if on_event:
            on_event({"type": "check_started", **action.model_dump(exclude_none=True), "question": chosen.question})
        try:
            if action.target is not None:
                handles = coverage["supporting_records"][e.id]
                handle = next(h for h in handles if h["subject_id"] == action.target)
                packet = await bounded(catalog.inspect_support, e, action.target)
                if any(packet.get(k) != handle[k] for k in ("subject_id", "family", "frc", "citation")):
                    raise ValueError("inspection returned a different subject or citation")
                inspected[e.id].append(packet)
                entry["inspection"] = packet
                if on_event:
                    on_event({"type": "check_finished", **entry})
                return entry
            c = by_id[action.check]
            f = Finding.model_validate(await bounded(workers[c.worker], e, c))
            if (f.episode != e.id or f.check != c.id or
                    any(o.key not in c.produces for o in f.observations) or
                    not await bounded(catalog.verify, e, f)):
                raise ValueError("finding outside catalog contract")
            results[ticket] = f
            entry["finding"] = f.model_dump()
        except Exception as exc:
            entry["error"] = type(exc).__name__
        if on_event:
            on_event({"type": "check_finished", **entry})
        return entry

    advice_calls = 0
    revisions = []
    def record_revision(e, before, after):
        for key, (value, sources) in before.items():
            if after.get(key) != (value, sources):
                event = {"type":"fact_revised", "episode":e.id, "key":key, "previous":value,
                         "previous_sources":sources, "current":after.get(key, (None, ()))[0],
                         "current_sources":after.get(key, (None, ()))[1]}
                revisions.append(event)
                if on_event:
                    on_event(event)

    while True:
        agenda = []
        for e in episodes:
            eligible, known, conflicts, _ = view(e, checks, results)
            handles = coverage.get("supporting_records", {}).get(e.id, ())
            if hasattr(catalog, "inspect_support"):
                for handle in handles:
                    target = handle["subject_id"]
                    ticket = (e.id, support_check, target)
                    if ticket not in attempted:
                        candidate = Candidate(action=Action(episode=e.id, check=support_check, target=target),
                            question="Inspect the cited subject in its original scope",
                            supporting_subjects=handles, inspected_subjects=inspected[e.id],
                            episode_summary=e.summary, known=known, conflicts=conflicts)
                        agenda.append(((visits[e.id], -e.severity, 1, e.id, support_check, target), candidate, ticket))
            for check_id, ticket in eligible.items():
                if ticket in attempted:
                    continue
                c = by_id[check_id]
                predictions = {}
                for rule in catalog.conclusions:
                    for index, ground in enumerate(rule.grounds()):
                        if any(k in known and known[k] != v for k, v in ground.items()):
                            continue
                        tests = {k: v for k, v in ground.items() if k in c.produces and k not in known}
                        if tests:
                            predictions[rule.id if index == 0 else f"{rule.id}/{index}"] = tests
                candidate = Candidate(action=Action(episode=e.id, check=c.id), question=c.question,
                                      supporting_subjects=handles, inspected_subjects=inspected[e.id],
                                      tests_predictions=predictions, episode_summary=e.summary, known=known, conflicts=conflicts)
                priority = c.priority + (priority_adjustments or {}).get(c.id, 0)
                agenda.append(((visits[e.id], -e.severity, -priority, e.id, c.id), candidate, ticket))
        agenda.sort(key=lambda entry: entry[0])
        if not agenda:
            stop = "agenda_exhausted" if episodes else "no_candidate"
            break
        if len(attempted) >= max_checks or clock() >= end:
            stop = "budget_exhausted"
            break
        # Keep the model prompt bounded. The deterministic agenda retains all entries.
        shortlist = agenda[:12]
        _, chosen, ticket = shortlist[0]
        reviewed = False
        if advisor and results and advice_calls < max_advice:
            advice_calls += 1
            try:
                advice = await bounded(advisor.review, intent, [x[1] for x in shortlist])
                audit.append({"advice": advice.model_dump(exclude_none=True)})
                if advice.mode == "finish":
                    settled = coverage["complete"] is True and not coverage.get("missing_selectors_or_inspection") and len(found) <= max_episodes
                    for episode in episodes:
                        _, facts, conflicts, _ = view(episode, checks, results)
                        supported = any(rule.level == "supported" and
                            rule.supported_by(facts) for rule in catalog.conclusions)
                        settled = settled and supported and not conflicts
                    # Remaining producers could revise a claim or unlock a rival.
                    causal_keys = {k for rule in catalog.conclusions for ground in rule.grounds() for k in ground}
                    for c in reversed(checks):
                        if causal_keys.intersection(c.produces):
                            causal_keys.update(c.requires)
                    if settled and all(x[1].action.target is None and not causal_keys.intersection(by_id[x[1].action.check].produces) for x in agenda):
                        stop = "supported_finish"
                        break
                else:
                    match = next((x for x in shortlist if x[1].action == advice.action), None)
                    if match:
                        _, chosen, ticket = match
                        reviewed = True
            except Exception as exc:
                audit.append({"advisor_error": type(exc).__name__})
        if planner and not reviewed:
            try:
                requested = await bounded(planner.choose, intent, [x[1] for x in shortlist])
                match = next((x for x in shortlist if x[1].action == requested), None)
                if match is None:
                    raise ValueError("ineligible planner selection")
                _, chosen, ticket = match
            except Exception as exc:
                audit.append({"planner_fallback": type(exc).__name__})
        # An episode can invalidate its own prerequisites after any observation.
        # Dispatch one check per episode per batch, then recompute the agenda.
        batch = [(chosen, ticket)]
        occupied = {chosen.action.episode}
        capacity = min(parallelism, max_checks - len(attempted))
        for _, other, other_ticket in agenda:
            if len(batch) >= capacity:
                break
            if other.action.episode not in occupied:
                batch.append((other, other_ticket))
                occupied.add(other.action.episode)
        previous = {eid: view(by_episode[eid], checks, results)[3] for eid in occupied}
        audit.extend(await asyncio.gather(*(execute(candidate, key) for candidate, key in batch)))

        for eid in sorted(occupied):
            record_revision(by_episode[eid], previous[eid], view(by_episode[eid], checks, results)[3])

    report = []
    for e in episodes:
        eligible, known, conflicts, resolved = view(e, checks, results)
        claims = []
        for rule in catalog.conclusions:
            grounds = rule.supported_by(known)
            if grounds:
                keys = {k for ground in grounds for k in ground}
                claims.append({"rule": rule.id, "text": rule.text, "level": rule.level,
                               "justifications": [{k: {"value":known[k], "sources":resolved[k][1]} for k in ground} for ground in grounds],
                               "sources": sorted({s for k in keys for s in resolved[k][1]})})
        active_sources = {source for _, sources in resolved.values() for source in sources}
        provenance = {o.source: {"derived_from": o.derived_from, "observation_point": o.observation_point,
                                 "verification_state": o.verification_state, "fact":o.key,
                                 "measurement": o.measurement.model_dump() if o.measurement else None}
                      for ticket in eligible.values() if ticket in results
                      for o in results[ticket].observations if o.source in active_sources}
        hypotheses = []
        if interpreter and known and clock() < end:
            try:
                interpretation = await bounded(interpreter.interpret, intent, e, known, conflicts)
                for h in interpretation.hypotheses:
                    keys = set(h.supporting_facts + h.counterevidence_facts)
                    if keys <= known.keys():
                        hypotheses.append({**h.model_dump(), "citations": {k: resolved[k][1] for k in sorted(keys)}})
            except Exception as exc:
                audit.append({"episode": e.id, "interpretation_error": type(exc).__name__})
        report.append({"episode": e.model_dump(), "inspections": inspected[e.id], "facts": known, "conflicts": conflicts,
                       "claims": claims, "provenance": provenance, "provisional_hypotheses": hypotheses, "pending": [c for c, t in eligible.items() if t not in attempted],
                       "gated": {c.id: {k: v for k, v in c.requires.items() if known.get(k) != v}
                                 for c in checks if c.id not in eligible}})
    return {"snapshot": catalog.snapshot, "intent": intent, "scope": scope.model_dump(), "stop": stop,
            "figures": investigation_figures(report, audit),
            "revisions": revisions, "coverage": coverage, "discovery_truncated": len(found) > max_episodes or coverage["complete"] is False, "episodes": report, "audit": audit}
