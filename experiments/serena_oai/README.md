# Read-only Serena / OpenAirInterface pilot

The existing diagnostic harness is unchanged. This entry point links Pydantic
Deep Agents to a local Serena MCP server. The agent sees only symbol lookup,
references, symbol outlines and file reads. It does not edit source, execute
shell commands, run the modem, or use traces.

## Online preparation

1. Use a clean Python 3.12 environment, then install
   `python -m pip install -r experiments/serena_oai/requirements.txt`.
   Keep this environment separate from production. On a connected Linux system
   matching the secure host, `serena download-ls-dependencies cpp` fetches clangd.
   For an offline transfer use approved, target-compatible dependencies; point
   Serena at the installed clangd binary with `ls_specific_settings.cpp.ls_path`.
2. Use a separate **public** OpenAirInterface checkout at
   `1144b7b4f8560b7ae55bdbf327870224075c4555`. Follow OAI's [build guide](https://github.com/OPENAIRINTERFACE/openairinterface5g/blob/1144b7b4f8560b7ae55bdbf327870224075c4555/doc/BUILD.md) for one NR UE target.
   Put its CMake-generated `compile_commands.json` at the checkout root
   (a symlink is fine). Keep the generated headers and recorded paths available.
   Do not put OAI source, binaries, model credentials or private docs in Git.
3. In that checkout's `.serena/project.yml` set:

   ```yaml
   project_name: public-oai
   language_servers: [cpp]
   read_only: true
   # Optional for offline use:
   # ls_specific_settings:
   #   cpp:
   #     ls_path: /approved/tools/clangd/bin/clangd
   ```

## Checks

Run from the harness repo, with the environment activated:

```sh
python experiments/serena_oai/pilot.py /path/to/public/oai --expect 'use previous timing_advance'
```

The scripted model calls Serena through the actual MCP connection. It checks
that the result contains the `UE_thread` function body and the expected marker.
No credential or model endpoint is needed by this check. It does not score
reasoning or establish that the entire build was indexed.

For an actual model trial, use an approved model and add a reviewed Recall guide
with `--skill /path/to/short-guide.md` when ready. Keep that guide out of the
public OAI trial if it contains private implementation information.

```sh
python experiments/serena_oai/pilot.py /path/to/public/oai \
  --model YOUR_APPROVED_PYDANTIC_MODEL_ID \
  --question 'In UE_thread, which timing advance determines the TX timestamp, and how does a change affect the write size? Cite the source.'
```

In a separate run, compare with the same prompt and the guide added. Expected:
prior carried TA determines the timestamp; the new-minus-prior correction
adjusts the block size before the carried value is updated. Score evidence
and reasoning separately. For cross-module tests, use the actual build
configuration and verify known references on both sides before relying on
missing references.

## What was tested

The MCP symbol-body smoke test passed on a tiny compiled C fixture and the
public pinned OAI source using a one-file, partial compilation database.
Full OAI CMake configuration stopped on a missing system `libconfig`
dependency in the test environment. No full-build index, cross-module
coverage, or live model reasoning result is claimed.

## Model-led comparison

For a local OpenAI-compatible runtime, pass `--base-url http://127.0.0.1:PORT/v1`
and its configured model name. Set `PILOT_MODEL_API_KEY` if the endpoint requires
one. The pilot disables Serena usage reporting. This does not change your
company's policy on model traffic; keep internal sources and traces on approved
systems.

`--profile baseline` uses the original Serena lookups. `--profile guided` adds
bounded literal searches and small numbered source windows. It asks for a
writer, a consumer, and the relevant guard or ordering before drawing a
conclusion. Use `--trace path.json` to inspect which tools the model chose.
The trace may reveal internal identifiers if used on private code.

Change one investigation behavior at a time. Keep the model, question, code
revision and request limit fixed. Compare which code the model actually opened,
whether the conclusion follows from it, and whether missing evidence was
reported. A faster or more confident answer alone is not a win.

The case in `ntn_timing_question.txt` is a source-only cross-file question.
Pass its contents as `--question`. Do not include the scoring notes below in
the model input. The optional `--json-router` mode is restricted to a local
OpenAI-compatible model endpoint with JSON Schema support. With the guided
profile, it starts with a literal lookup, limits file queries to paths observed
by tools, and passes failed calls back to the model. Serena is still registered
as a Pydantic toolset. The model, not the benchmark runner, chooses each lookup.

### Scoring notes

- The geometry-based NTN writer is `apply_ntn_timing_advance_and_doppler` in
  `openair1/PHY/NR_UE_TRANSPORT/nr_ntn_l1.c:35–109`. It gates the TA write
  on `abs_subframe_tx >= 0`; a negative argument is the Doppler-only path.
- `executables/nr-ue.c:1253,1280–1295` calls the helper and later uses the
  previously carried TA for the timestamp. The block size subtracts
  `new_timing_advance - timing_advance`, and only then updates the carried TA.
- Give credit for each supported claim only if actual tool results included the
  relevant source. A correct guess or JSON printed as final text is not a pass.

### Initial live-model findings

Using Qwen2.5-Coder-3B-Instruct Q4_K_M locally via llama.cpp b12969, on the
pinned public source and a partial two-file compile database:

1. The plain native-tool pass printed tool-shaped JSON and an invented file
   name. Pydantic recorded zero tool calls, so this was not an answer.
2. A constrained JSON action produced real calls through Pydantic and Serena.
   The model guessed non-existent paths, so this did not establish code evidence.
3. Requiring discovery before a file read stopped the guessed-path behavior,
   but a strict literal lookup repeated an empty natural-language query. The
   guided profile now has a labelled keyword fallback; the router stops an exact
   repeat. The fallback was checked directly and returned leads in both files.
   A lead is not a verified match or proof of reasoning.

These are single-case development observations, not a general capability score.

In the final guided replay the model chose a literal search, a Serena symbol
lookup, and a Serena source read. It opened the NTN writer but never opened
the consumer's timestamp and block-size code. When it proposed the same lookup
again, the harness stopped and returned **incomplete**. This is better
navigation and failure reporting, not a cross-module reasoning pass. The next
benchmark should test whether explicitly tracking the unresolved consumer
keeps the agent moving without supplying the answer.

## Lookup recovery checkpoint

The JSON router now keeps a compact list of search hits in files the agent has
not yet opened, even when earlier tool messages drop out of its recent context.
It feeds a repeated or undiscovered-path lookup back to the model once, without
executing that lookup. The model chooses the next action; there is no stored
route, source filename, or answer for either benchmark question. Search hits
remain leads, not proof, and opening a file does not mean the whole file was
inspected.

With Serena and clangd already installed, verify the recovery behavior:

```sh
python experiments/serena_oai/test_recovery.py
```

The controlled test creates a temporary C fixture and scripts the replies of a
local model endpoint, including a repeated lookup. It verifies that the repeat
isn't sent to the tool, a lead remains visible, and a real Serena MCP lookup then
returns the function body. This tests the harness, not model reasoning.

For a second live-model check, pass the text of `ul_callback_question.txt` as
`--question` using the same flags and no skill. Score separately whether the
agent opens the binding in `NR_IF_Module.c` and the invocation in `nr-ue.c`,
then correctly cites the callback target and the TX frame and slot fields.

## Build-derived UE index checkpoint

The first pilot's two hand-written compiler commands have been superseded for
benchmarking. This checkpoint used OAI's own RelWithDebInfo build configuration
on Debian/x86-64 (CMake 4.5, clangd 19.1.2). Build the NR/LTE RRC and tracer
headers before opening the tree in Serena. You do not need a running modem.

With the pinned public checkout, its build dependencies and its supported
`asn1c` available, use a separate, single-config CMake build directory:

```sh
mkdir -p "$OAI_BUILD/.cmake/api/v1/query"
touch "$OAI_BUILD/.cmake/api/v1/query/codemodel-v2"
cmake -S "$OAI_SRC" -B "$OAI_BUILD" \
  -DCMAKE_BUILD_TYPE=RelWithDebInfo -DCMAKE_EXPORT_COMPILE_COMMANDS=ON \
  -DENABLE_TESTS=OFF -DENABLE_PHYSIM_TESTS=OFF
cmake --build "$OAI_BUILD" --target gen_nr_rrc_hdrs gen_lte_rrc_hdrs generate_T -j 4
python experiments/serena_oai/scope_compile_db.py \
  "$OAI_BUILD" "$OAI_BUILD/compile_commands.ue.json"
```

Make the scoped database available to clangd at the checkout root as
`compile_commands.json` (a symlink is fine). Preserve any existing file first.
The scoping script keeps OAI's compiler flags intact and uses CMake's target
dependencies rather than picking source folders by name. It excludes generated
translation units; generated headers are still used through the build's include
paths. Set project-relative paths on the target machine, not from a copied DB.

**Verified:** Serena's semantic reference lookup found the NTN timing helper's
references in the UE thread and the UE TX-side use of the `ul_indication`
field. Clangd's checks for `nr_ntn_l1.c`, `nr-ue.c` and `NR_IF_Module.c`
each reported zero errors. This is a target-scoped static navigation check,
not an exhaustive index audit, a full modem build, or a live-model reasoning
pass. No Recall skill or persistent agent memory was used.

## Native investigation state

The guided profile gives the model a small per-run list of unopened C/C++ source
leads, files with a targeted read, and tool failures. It leaves the model free
to ignore a lead or choose another lookup. A file on either list is not proof
that the claim is supported. The summary isn't saved across runs.

Run `python experiments/serena_oai/test_investigation_state.py` to verify the
handoff through the Deep Agents native tool loop without calling a hosted
model. The test scripts the model to isolate the harness; it does not measure
the model's ability to choose or interpret a lookup.

With Serena and clangd already available, `python
experiments/serena_oai/test_serena_navigation_state.py` additionally checks the
handoff from a real Serena lookup to a targeted source read on a synthetic C
fixture.

## Review-only improvement loop

The investigator still chooses its own tool sequence. The outer experiment is
separate: one Pydantic proposal may toggle either lead tracking or a short
semantic lookup hint. It cannot edit files, choose test cases, invoke user
tools, change permissions, or grade an answer.

Call `experiment(incumbent, propose, evaluate, development=..., holdout=...)`.
A trusted runner supplies a fixed model, prompt, tool budget, and independent
evidence scorer through `evaluate`. It starts both arms fresh. For each case,
the scorer reports supported claim IDs, tool count, run completion, and
unsupported claims; neither the proposer nor the investigator gets the answer
key. Development and holdout case IDs must be disjoint. A lost claim or
unsupported-claim regression rejects the candidate; efficiency alone requires
at least 20% fewer calls across two or more cases. Passing both sets yields a
review recommendation, not a config change, commit, or deployment. A new
candidate needs fresh holdouts if earlier outcomes informed the proposal.

Map the two settings to the native pilot's `--no-lead-tracking` and
`--semantic-hint` flags while keeping `--profile guided` in both arms. For an
offline check of the proposal contract and acceptance rules, run
`python experiments/serena_oai/test_improvement_loop.py`. That test uses scripted
scores and a scripted Pydantic proposer, not a live model or live loop gain.

One prior live Sol pair, before this outer loop: both arms answered the NTN
timing question with source evidence, lead tracking off used 15 lookups and
on used 13, and neither chose semantic Serena tools. This single pair does
not establish a general gain.

## Independent source audit

On a public benchmark run, use `--source-audit /path/to/new-receipt.json` to
save the answer and its actual successful source reads in a new private local
file. This is opt-in because the receipts contain source text. The offline
`oai_source_rubric.py CASE SOURCE RECEIPT` checks whether each required anchor
was read from the expected file at the cited line. Search hits, failed reads
and unrelated lines do not count. It currently measures explicit file span
reads, not text in symbol or reference summaries. Use project-relative
`path/to/file.c:line` or `path/to/file.c:first-last` citations.

Opening and citing the right lines is not the same as interpreting them
correctly. Use an independent answer review and `reviewed_score` to supply the
experiment evaluator; never let the investigator confirm its own claims. The
three published OAI keys make regression cases, not secret holdouts for anyone
who has already seen them. Reserve fresh cases for deciding promotion.

## Preserve the answer turn

On the native model path, add `--reserve-answer-turn --timeout-seconds 160`
to reserve the last model request for synthesis. If the clock is already close
to the deadline before a request starts, it requests synthesis sooner. Both
Serena and local investigation tools are withheld on that turn. This does not
make an in-flight lookup or model request finish before the deadline.

If a request limit or timeout still aborts the run, the pilot prints a short
**incomplete** report of actual successful source reads (at most three files),
without guessing an answer. The exit status is nonzero and an opt-in
`--source-audit` receipt is marked incomplete. This is not a passing run.

`python experiments/serena_oai/test_final_turn.py` checks request exhaustion
and timeout handling offline. The Serena integration test also checks that the
final native turn can't choose more MCP tools and that a prior source read
still scores. Neither test is a live Sol rerun.

## Paired final-turn replay

`paired_replay.run_pair(source, out, case, model_name, model_factory)` runs the
same public-code question twice on fresh native agents. The caller supplies
a fresh instance of the same authorized model for each arm; this helper does
not sign in or load API keys. Use a new output directory. Defaults match the
earlier hard-case limit: ten model requests including the final answer, and
160 seconds per arm. Leave lead tracking on and semantic hints off in both.
The only policy change is final-turn reservation; the baseline runs first.
If timing differences matter, repeat with a warm index and reverse the
order in a separate experiment. The summary fingerprints the question,
compile database, and rubric source files; use an unchanged pinned checkout
for both runs.

The summary records completion, actual cross-file evidence, semantic-tool
calls and timing separately. It never treats a faster incomplete answer as
an improvement. Source and answer receipts are kept in the private run
directory. Review the interpretation before feeding a score into the
improvement loop.

With the public UE index already built, run `python
experiments/serena_oai/test_paired_replay.py /path/to/public-oai` to verify the
full runner without hosted inference. The test uses real Serena and public
PUSCH source, but scripts when the model looks up and when it answers. That
checks the budget guard and audit plumbing, not live Sol performance.
