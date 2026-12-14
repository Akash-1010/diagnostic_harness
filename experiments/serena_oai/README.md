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
