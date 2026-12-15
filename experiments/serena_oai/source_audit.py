"""Independent check of cited source against the actual read receipts."""
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

from pydantic_ai.messages import ToolCallPart, ToolReturnPart

READS = {'read_source_span', 'read_file'}
CITE = re.compile(r'(?<![\w./-])([\w./-]+\.[ch]):(\d+)(?:[-–](\d+))?')
NUMBERED = re.compile(r'^([\w./-]+\.[ch]):(\d+): (.*)$')


@dataclass(frozen=True)
class Anchor:
    key: str
    path: str
    line: int
    marker: str


def collect(messages, answer: str | None) -> dict:
    """Create a local receipt from paired tool calls and returns, not model prose."""
    calls = {}
    reads = []
    for m in messages:
        for part in m.parts:
            if isinstance(part, ToolCallPart):
                if part.tool_name in READS:
                    calls[part.tool_call_id] = (part.tool_name, part.args_as_dict())
            elif isinstance(part, ToolReturnPart) and part.outcome == 'success':
                call = calls.get(part.tool_call_id)
                if call and call[0] == part.tool_name:
                    reads.append({'tool': call[0], 'args': call[1], 'content': part.content})
    return {'completed': answer is not None, 'answer': answer or '',
            'tool_calls': sum(isinstance(p, ToolCallPart) for m in messages for p in m.parts),
            'reads': reads}


def _text(data):
    if isinstance(data, str):
        return data
    if isinstance(data, dict) and set(data) >= {'type', 'text'} and data['type'] == 'text':
        return data['text'] if isinstance(data['text'], str) else ''
    if isinstance(data, list) and len(data) == 1:
        return _text(data[0])
    return ''


def verify(receipt: dict, source: Path, anchors: tuple[Anchor, ...]) -> dict:
    verified = set()
    source = source.resolve()
    for read in receipt['reads']:
        tool, args = read['tool'], read['args']
        if tool not in READS:
            continue
        path = args.get('file') if tool == 'read_source_span' else args.get('relative_path')
        if not isinstance(path, str):
            continue
        file = (source / path).resolve()
        if not file.is_relative_to(source) or not file.is_file() or file.suffix not in {'.c', '.h'}:
            continue
        lines = file.read_text(errors='replace').splitlines()
        text = _text(read['content'])
        if tool == 'read_source_span':
            first, last = args.get('first_line'), args.get('last_line')
            if not isinstance(first, int) or not isinstance(last, int) or not 1 <= first <= last:
                continue
            observed = []
            for line in text.splitlines():
                m = NUMBERED.fullmatch(line)
                if m and m[1] == path and first <= int(m[2]) <= last:
                    observed.append((int(m[2]), m[3], 400))
        else:
            first = args.get('start_line', 0)
            last = args.get('end_line')
            # Unsupported bounds are not guessed.
            if not isinstance(first, int) or first < 0 or (last is not None and
                    (not isinstance(last, int) or last < first)):
                continue
            observed = [(i, s, None) for i, s in enumerate(text.splitlines(), first+1)
                        if last is None or i <= last+1]
        for n, line, limit in observed:
            if n <= len(lines) and lines[n-1][:limit] == line:
                verified.add((path, n))

    citations = [(m[1], int(m[2]), int(m[3] or m[2])) for m in CITE.finditer(receipt['answer'])]
    found = []
    for anchor in anchors:
        f = (source / anchor.path).resolve()
        if not f.is_relative_to(source) or not f.is_file():
            raise ValueError(f'missing rubric source for {anchor.key}')
        src = f.read_text(errors='replace').splitlines()
        if not 1 <= anchor.line <= len(src) or anchor.marker not in src[anchor.line-1]:
            raise ValueError(f'rubric/source mismatch for {anchor.key}')
        if (anchor.path, anchor.line) in verified and any(
                p == anchor.path and a <= anchor.line <= b for p,a,b in citations):
            found.append(anchor.key)
    return {'completed': receipt['completed'], 'tool_calls': receipt['tool_calls'],
            'verified_anchors': found, 'missing_anchors': [a.key for a in anchors if a.key not in found],
            'unread_citations': [(p,a,b) for p,a,b in citations if not any(
                path == p and a <= n <= b for path,n in verified)],
            'semantic_correctness': 'review_required'}


def write_receipt(path: Path, messages, answer: str | None) -> None:
    def private_opener(filename, flags):
        return os.open(filename, flags, 0o600)

    with open(path, 'x', opener=private_opener) as stream:
        json.dump(collect(messages, answer), stream, indent=2, default=str)
        stream.write('\n')


def reviewed_score(report: dict, confirmed: frozenset[str], unsupported: int):
    """Adapt an independent review to the experiment loop; never infer correctness from citations."""
    from improvement_loop import Score

    if unsupported < 0 or not confirmed <= frozenset(report['verified_anchors']):
        raise ValueError('A reviewer cannot confirm claims without verified source anchors.')
    return Score(claims=confirmed, tool_calls=report['tool_calls'],
                 completed=report['completed'], unsupported=unsupported + len(report['unread_citations']))
