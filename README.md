# NR diagnostic harness

A bounded incident controller over a governed 5G NR evidence catalog. Pydantic Deep Agents supplies the planner, optional evidence workers, and hypothesis interpreter. The host owns dispatch, validation, branch eligibility and termination. The JSON adapter and two synthetic episodes let you run the complete loop offline.

## Run

Requires Python 3.11.5 or later. From this repository:

```sh
python -m pip install -e .
nr-rca examples/uplink.json "Find degradation across both carriers" > report.json
nr-rca examples/uplink.json "Investigate the retry" --cc CC1 --max-checks 12
python -m unittest discover -s tests -v
```

For a provider-backed run, install its Pydantic AI provider dependencies (for OpenAI, `pip install -e '.[openai]'`), configure its credentials, and pass `--model PROVIDER:MODEL`. From Python, pass your existing Pydantic AI model object to `DeepPlanner`, `DeepInterpreter` and any `DeepEvidenceWorker`. The offline policy uses bounded, deterministic priority ordering. The model chooses among eligible actions and can propose provisional explanations and a discriminating observation. Accepted claims require catalog-defined evidence predicates. The controller gives custom workers no scheduling authority.

## Attach your office backend

Implement the `Catalog` protocol in `nr_rca/contracts.py`. Each instance binds one immutable snapshot, its build-specific checks and its conclusion rules.

1. Implement `discover(intent, scope, limit)` as an indexed, backend-side scan over procedure outcomes, stalls, changes and rare events. Return up to `limit` ranked candidates with stable IDs, anchor times, SIM, carrier, signal labels, and citations. The controller requests one extra candidate to detect truncation. Restrict incident anchors to the requested interval. Context for an anchor may come from outside it. The sample JSON adapter ranks already-discovered candidates and is intended for small exports.
2. Implement `run(episode, check)` as a bounded projection and scoped join. Keep the hundreds of raw fields in the backend. Normalize symbol time and configuration epochs there. For cross-SIM/CC attribution, resolve both participants and the arbitration disposition at the same occasion. Mere temporal overlap cannot support a blocker claim.
3. Implement `verify(episode, finding)` against the governed store. Validate observation value, trace semantics, citation, snapshot and occasion. Accept a supersession only when the catalog establishes that it corrects the same fact on the same occasion. Give independently correctable observations distinct source IDs. Treat an unavailable trace as unknown. The JSON adapter trusts its input file as the authority.
4. Add domain checks and worker callables. An example worker registration is below. Each check declares its required and produced facts; the controller rejects cyclic dependencies. An independent reconciliation check may correct a previous fact. Multiple incompatible observations leave a conflict until a governed revision resolves it. The host recomputes dependent evidence after each result and retains previous attempts in the audit.
5. Version rules and mappings with the release and modem build. Skills can supply expert guidance to a worker, and an MCP-backed adapter can implement the catalog operations. Validate any returned findings through the same snapshot. The included gap predicate covers only the ordinary UL-SCH restriction and the RA exception handoff in TS 38.321 V18.5.0 §5.14. It consumes normalized scope and activation facts. Other restrictions and actual TX execution need separate evidence. [3GPP specification](https://www.etsi.org/deliver/etsi_ts/138300_138399/138321/18.05.00_60/ts_138321v180500p.pdf)

```python
from nr_rca.agents import DeepEvidenceWorker, DeepInterpreter, DeepPlanner
from nr_rca.contracts import Scope
from nr_rca.controller import investigate

async def diagnose(catalog, model, intent):
    return await investigate(
        catalog, intent, Scope(), planner=DeepPlanner(model),
        workers={"interpret": DeepEvidenceWorker(model, catalog)},
        interpreter=DeepInterpreter(model), max_episodes=8, max_checks=24,
        timeout_s=20, deadline_s=180,
    )
```

Give a check the worker name `interpret` to use that worker. Other checks default to the direct catalog operation. Each incident dispatches one check at a time so its next choice sees the latest state. Separate incident coroutines may run concurrently against a concurrency-safe backend. Evidence and model adapters must use cancellation-aware asynchronous I/O and enforce their own network timeouts.

## Examples and stopping behavior

In the bundled fixture, UL17 is a suppressed SIM1/CC0 opportunity with a cited SIM2/CC0 arbitration decision. Its power branch is gated. For UL21, an authorized correction replaces an erroneous suppression join with observed execution. The controller can then use a peer CRC result and localize the failure. These are synthetic normalized dispositions; a production decoder must supply their equivalents.

The report includes citations, conflicts, pending/gated checks, and the attempted actions. An empty claim list is unresolved. Agenda exhaustion means all eligible actions were attempted; inspect check errors and trace coverage. A worker error consumes an attempt. A revised prerequisite can enable a fresh attempt. Model selection errors fall back to the deterministic agenda. Discovery adapter errors propagate to the caller. Max checks, candidates, model requests per invocation, and time limits bound each case. No automatic retry or learning step changes the source evidence.

## Learn from reviewed cases

Record whether a completed check helped an engineer discriminate the cause. Group reviews by build, rule version and investigation family using a profile of your choice.

```sh
nr-rca-review history.sqlite NR18-buildA-UL report.json UL17 arbitration useful
nr-rca examples/uplink.json --history history.sqlite --profile NR18-buildA-UL
```

Routing applies a bounded priority adjustment based on reviewed outcomes. Re-reviewing the same check replaces its rating. Reviewed history can influence ordering among eligible checks. New causal rules, telemetry semantics and skills enter through the versioned catalog or worker registry. Evaluate changes on held-out incidents including healthy windows and missing traces.

Use `--parallelism 2` to run checks on two distinct episodes concurrently.
The controller shares one incident check budget across workers and refreshes
prerequisites between batches. Choose a concurrency level your evidence adapter
supports. With a model planner, each candidate now carries the outstanding
predictions it can test for catalog-defined explanations.

### Local investigation chat

Run `nr-rca-chat examples/uplink.json` after installing the package, and open
the printed localhost URL. Each message runs an independent investigation against
the same snapshot. Expand activity for check results or a conclusion for its
sources. Chat history lives in the current browser page. Add `--model PROVIDER:MODEL`
to use the existing model planner and interpreter. The UI streams controller
events and introduces no question-routing policy.

The completed report exposes a GUI-independent `figures` array. The current
snapshot adapter emits an episode-anchor timeline with source handles and a
per-episode count of attempted diagnostic checks derived from the audit.
The chat renderer displays both inside the answer. Studio can consume the same
array from the final report event. Timeline units here are snapshot nanoseconds;
a Studio FRC series requires its own explicit clock and unit.

### Blind region replay and investigation review

`nr-rca examples/region.json "What happened?" --max-pages 2` runs a native FRC
replay with no predeclared episodes. Page one contains ordinary measurements;
page two contains deviations from the provider-supplied baseline. Set
`--max-pages 1` to see incomplete coverage. This first discovery detector
compares failure fractions to baseline; other provider implementations can use
different discovery mechanisms. Scope via SIM, CG, CC and half-open FRC bounds.
The replay distinguishes missing selectors from inspectable deviations.

A paged provider implements async `discover_region(intent, scope, limit, max_pages)`
and the existing check and verification operations. Discovery returns scoped
episodes and coverage including session, capture fingerprint and clock. Each
provider is bound to an immutable snapshot. Legacy providers retain discover().

With a configured inference model, add `--advisor` for bounded independent
challenge during investigation. Add `--references excerpts.json` for an initial
research review over a JSON object mapping approved reference IDs to excerpts.
Reviews select eligible actions and are audited as provisional reasoning.
Finish requests require complete discovery, supported claims across episodes,
no conflicts and no eligible checks affecting the causal prerequisites.
Verified observations may declare source lineage, observation point and
verification state. The report includes active provenance and revision events.

### Compare baseline and challenger

Run `python -m nr_rca.evaluate examples/region.json examples/region.truth.json --budget 4 8 16`.
The evaluator gives each arm a fresh catalog, the same question and the same
check budget. The separate answer key is visible only to the scorer. Missing
and unexpected episodes and claims are reported separately. Offline mode uses a
scripted challenger to test scheduling. Pass `--model PROVIDER:MODEL` for a
model-backed comparison; equal check budgets do not guarantee equal token use.

### Public incident discovery tests

Run `python -m unittest discover -s tests -p test_public_incident_discovery.py -v`.
These cases exercise the region scanner with a generic question and a one-result
budget. They reuse the successful/unsuccessful Msg3 examples from
[srsRAN discussion 1292](https://github.com/srsran/srsRAN_Project/discussions/1292)
and uplink OK/NOK counters from experiment 1 of
[srsRAN issue 1391](https://github.com/srsran/srsRAN_Project/issues/1391).
Only the page layout, row identities, scope, clock anchors and screening threshold
are synthetic. The incident URLs identify the source reports. No governed
findings or RCA rules are supplied. The assertions score retrieval and paging
coverage. They do not measure relevance of supporting evidence such as timing
advance or performance on a live capture.

The Msg3 supporting-record gate scores retrieval separately from episode
localization. Region rows may publish an attempt join key and a comparison
cohort. Within the scanned pages and SIM/CG/CC, discovery returns same-attempt
families and a successful same-family control in
`coverage.supporting_records[episode_id]`. The replay parameter `support_limit`
caps returned handles per candidate (zero selects anomaly-only discovery).
These records are context for inspection, not verified causal findings.
Test labels and correlations come from a synthetic layout of public reports;
the responder's illustrative PRACH record is an intentional distractor.

Region discovery ranks by the unrounded excess failure fraction, then FRC and
subject ID. Visible support handles can be selected via the generic
`inspect_support` action with an exact `target`. Successful inspections consume
the shared check budget and enter the audit and subsequent planner context.
The evaluator accepts `--inspection-truth PATH` to score required inspections
separately from displayed handles and final claims.

### Blind planner comparison

Run `python -m nr_rca.blind_eval examples/msg3.blind.json examples/msg3.truth.json`
for the offline scheduling control. Add `--model PROVIDER:MODEL` to run the
48-case matrix against your configured backend. Each pair receives the same
layout, prompt and check budget. Variants reverse row order and remove the RAR
attempt association. The scorer accepts either of two predeclared two-record
inspection paths for this retrieval task. Neither path establishes the cause.
Only the fixture generator/scorer accesses the answer key. The model sees visible
handles. The report includes fallback counts, actual advisor calls, first useful
inspection, and estimated price when available. A one-check budget can end
before the advisor runs. Inspect fallback counts before attributing outcomes
to model judgment. These are repeated variants of one incident.
