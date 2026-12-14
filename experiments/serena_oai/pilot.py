"""Read-only Pydantic Deep Agents + Serena pilot for a local C project."""
import argparse
import json
import os
import shutil
from pathlib import Path

from fastmcp.client import Client
from fastmcp.client.transports import StdioTransport
from pydantic_ai import UsageLimits
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.mcp import MCPToolset
from pydantic_ai.models.function import FunctionModel
from pydantic_deep import DeepAgentDeps, create_deep_agent

TOOLS = {"find_symbol", "find_referencing_symbols", "get_symbols_overview", "read_file"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Serena project with compile_commands.json")
    parser.add_argument("--model", help="Approved Pydantic model ID; omit for scripted MCP smoke test")
    parser.add_argument("--question")
    parser.add_argument("--skill", type=Path, help="Optional reviewed module guide")
    parser.add_argument("--expect", help="Optional source marker required by the scripted test")
    parser.add_argument("--symbol", default="UE_thread")
    parser.add_argument("--file", default="executables/nr-ue.c")
    args = parser.parse_args()
    if bool(args.model) != bool(args.question):
        parser.error("--model and --question must be supplied together")
    root = args.source.resolve(strict=True)
    if not (root / "compile_commands.json").is_file():
        parser.error("provide a project-root compile_commands.json for this build")
    command = shutil.which("serena")
    if not command:
        parser.error("install Serena and activate its environment")
    env = dict(os.environ)
    # Do not pass model credentials to the code tool subprocess.
    for key in tuple(env):
        if key.endswith(("_API_KEY", "_TOKEN", "_SECRET")):
            env.pop(key)
    transport = StdioTransport(command, [
        "start-mcp-server", "--project", str(root), "--language-backend", "LSP",
        "--mode", "no-onboarding", "--agent-interface", "tools",
        "--enable-web-dashboard", "false", "--open-web-dashboard", "false",
    ], cwd=str(root), env=env)
    mcp = MCPToolset(Client(transport, timeout=180)).filtered(
        lambda ctx, definition: definition.name in TOOLS
    )
    returned = []
    def smoke(messages, info):
        tool_result = next((part for msg in reversed(messages) for part in msg.parts
                            if isinstance(part, ToolReturnPart) and part.tool_name == "find_symbol"), None)
        if tool_result is None:
            assert "find_symbol" in {tool.name for tool in info.function_tools}
            return ModelResponse(parts=[ToolCallPart("find_symbol", {
                "name_path_pattern": args.symbol, "relative_path": args.file, "include_body": True,
            })])
        returned.append(json.dumps(tool_result.content, default=str))
        return ModelResponse(parts=[TextPart("Serena returned a symbol lookup result.")])
    model = args.model if args.model else FunctionModel(smoke)
    guide = ""
    if args.skill:
        body = args.skill.read_text()
        if len(body) > 12_000:
            parser.error("use a short reviewed module guide (up to 12,000 characters)")
        guide = "\n\nReviewed module guide (check claims against the source):\n" + body
    agent = create_deep_agent(
        model=model, mcp_servers=[mcp],
        instructions=("Use only read-only code lookup. Cite exact files and symbols. "
                      "Report unknown dependencies rather than guessing. "
                      "A static source path does not establish which branch executed." + guide),
        include_filesystem=False, include_execute=False, include_subagents=False,
        include_skills=False, include_todo=False, include_memory=False,
        web_search=False, web_fetch=False, context_manager=False, cost_tracking=False,
    )
    result = agent.run_sync(args.question or "Look up the test symbol.",
                            deps=DeepAgentDeps(), usage_limits=UsageLimits(request_limit=12))
    if not args.model:
        payload = returned[0] if returned else ""
        if args.symbol not in payload or args.file not in payload or "body" not in payload:
            raise SystemExit(f"Smoke test failed: no expected source body: {payload[:500]}")
        if args.expect and args.expect not in payload:
            raise SystemExit("Smoke test failed: expected source marker absent")
        print(f"PASS: Pydantic Deep Agents → Serena MCP → {args.file}:{args.symbol}")
        print("Scripted tool-wiring test; it does not score model reasoning.")
    else:
        print(result.output)


if __name__ == "__main__":
    main()
