"""Keep a tool-free answer turn and retain observed evidence on limits."""
from pathlib import Path

from pydantic_ai import RunContext

from source_audit import collect, _text


def answer_due(ctx, reserve_seconds: float = 18) -> bool:
    remaining_time = ctx.remaining_time()
    cap = ctx.usage_limits.request_limit if ctx.usage_limits else None
    return ((cap is not None and ctx.usage.requests >= cap - 1)
            or (remaining_time is not None and remaining_time <= reserve_seconds))


async def keep_investigation_tool(ctx, definition):
    return None if answer_due(ctx) else definition


def install_final_instructions(agent):
    @agent.instructions
    def instructions(ctx: RunContext):
        if answer_due(ctx):
            return (
                'Final answer turn: no more lookups. Answer the original question from source '
                'you actually read. Cite the relevant lines. Distinguish what is supported, what '
                'is an inference, and what remains unresolved. If evidence is incomplete, give '
                'the useful supported portion instead of guessing.'
            )
        return None


def partial_report(messages, reason: str) -> str:
    """Plain quoted read receipts, not an inferred answer or successful benchmark."""
    reads = collect(messages, None)['reads']
    entries = []
    seen = set()
    for row in reversed(reads):
        args = row['args']
        path = args.get('file') or args.get('relative_path')
        if not isinstance(path, str) or path in seen or Path(path).is_absolute() or '..' in Path(path).parts:
            continue
        payload = _text(row['content'])
        if not payload or payload == 'Invalid span or source path.':
            continue
        if row['tool'] == 'read_file' and payload.lstrip().startswith(('{"error"', 'Error:')):
            continue
        start = args.get('first_line', args.get('start_line', 0))
        end = args.get('last_line', args.get('end_line'))
        loc = (f'{start}–{end}' if row['tool'] == 'read_source_span'
               else f'offset {start}–{end if end is not None else "end"} (zero-based)')
        clean = lambda text: ''.join(c if c.isprintable() else ' ' for c in text)
        excerpt = '\n'.join(f'    {clean(line)[:220]}' for line in payload.splitlines()[:5])
        entries.append(f'{clean(path)} ({loc}):\n{excerpt}')
        seen.add(path)
        if len(entries) == 3:
            break
    evidence = '\n\n'.join(entries) if entries else 'No successful source read was captured.'
    return (f'Incomplete: {reason}. The agent did not produce a final answer. '
            f'These are excerpts from successful reads, not a verified conclusion.\n\n{evidence}')
