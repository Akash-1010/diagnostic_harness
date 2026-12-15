"""Small, run-scoped navigation state for the native tool path."""
import re
from pathlib import Path

from pydantic_ai.messages import RetryPromptPart, ToolCallPart, ToolReturnPart
from pydantic_ai.tools import RunContext

PATH = re.compile(r"[A-Za-z0-9_./-]+\.(?:c|h|cc|cpp|hpp)\b")
LEAD_TOOLS = {"find_literal", "find_symbol", "find_referencing_symbols", "get_symbols_overview"}
READ_TOOLS = {"read_file", "read_source_span"}


def navigation_summary(messages, root: Path) -> str | None:
    calls = {}
    leads = {}
    opened = set()
    failed = 0
    for message in messages:
        for part in message.parts:
            if isinstance(part, ToolCallPart):
                try:
                    calls[part.tool_call_id] = (part.tool_name, part.args_as_dict())
                except ValueError:
                    continue
            elif isinstance(part, (RetryPromptPart, ToolReturnPart)):
                matched = calls.get(part.tool_call_id)
                if matched is None or matched[0] != part.tool_name:
                    continue
                if isinstance(part, RetryPromptPart) or part.outcome != "success":
                    failed += 1
                    continue
                name, arguments = matched
                if name == "read_source_span" and part.content == "Invalid span or source path.":
                    failed += 1
                    continue
                if name in LEAD_TOOLS:
                    for candidate in PATH.findall(str(part.content)[:12000]):
                        if candidate.startswith(("/", ".")) or ".." in Path(candidate).parts:
                            continue
                        path = (root / candidate).resolve()
                        if path.is_relative_to(root) and path.is_file():
                            leads[str(path.relative_to(root))] = None
                if name in READ_TOOLS:
                    path = arguments.get("relative_path") or arguments.get("file")
                    # A returned snippet is not proof that the whole file was inspected.
                    if isinstance(path, str) and part.content and path in leads:
                        opened.add(path)
    pending = [p for p in leads if p not in opened][:8]
    if not pending and not opened and not failed:
        return None
    return (
        "Navigation state for this run (not source evidence): "
        f"returned file leads not yet opened: {', '.join(pending) or 'none'}; "
        f"files with at least one targeted read: {', '.join(sorted(opened)[:8]) or 'none'}; "
        f"tool failures: {failed}. Open a relevant pending lead if it could settle an unresolved claim. "
        "You choose the next lookup; ignore irrelevant leads. If a lookup failed, change what you ask "
        "or report what you cannot establish. Do not cite this summary as evidence."
    )


def install_navigation_state(agent, root: Path) -> None:
    @agent.instructions
    def current_navigation(ctx: RunContext) -> str | None:
        return navigation_summary(ctx.messages, root)
