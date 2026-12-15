"""Run the same public-source question with and without a reserved answer turn.

The caller supplies a fresh authorized native model for each arm. This module
does not sign in, obtain credentials, or choose the model provider.
"""
from collections.abc import Callable
from hashlib import sha256
import json
from pathlib import Path
from time import monotonic

from pydantic_ai.exceptions import RunTimedOut, UsageLimitExceeded
from pydantic_ai.models import Model

from oai_source_rubric import CASES
from pilot import main as run_pilot
from source_audit import verify

QUESTIONS = {'ntn-timing': 'ntn_timing_question.txt', 'ul-callback': 'ul_callback_question.txt',
             'pusch-handoff': 'pusch_handoff_question.txt'}
SEMANTIC_LOOKUPS = {'find_symbol', 'find_referencing_symbols', 'get_symbols_overview'}


def _fingerprint(source: Path, case: str, question: str):
    return {
        'question_sha256': sha256(question.encode()).hexdigest(),
        'compile_db_sha256': sha256((source/'compile_commands.json').read_bytes()).hexdigest(),
        'rubric_source_sha256': {p: sha256((source/p).read_bytes()).hexdigest()
            for p in sorted({anchor.path for anchor in CASES[case]})},
    }


def run_pair(source: Path, out: Path, case: str, model_name: str,
             model_factory: Callable[[], Model], *, requests: int = 10, timeout: float = 160) -> dict:
    """Run both arms and verify evidence. Output is not a semantic grade or promotion."""
    if not 2 <= requests <= 50 or not 30 <= timeout <= 900:
        raise ValueError('Use 2–50 model requests and 30–900 seconds per arm.')
    source = source.resolve(strict=True)
    question = Path(__file__).with_name(QUESTIONS[case]).read_text().strip()
    fixed = _fingerprint(source, case, question)
    out.mkdir(mode=0o700)
    summary = {'case': case, 'model': model_name, 'request_limit': requests,
               'timeout_seconds': timeout, 'only_changed': 'reserve_answer_turn',
               **fixed, 'arms': {}}
    for label in ('baseline', 'reserve_final'):
        if _fingerprint(source, case, question) != fixed:
            raise RuntimeError('Source or compile database changed between arms.')
        trace, receipt = (out/f'{label}-{name}.json' for name in ('tools', 'receipt'))
        args = [str(source), '--model', model_name, '--profile', 'guided', '--question', question,
                '--max-model-requests', str(requests), '--timeout-seconds', str(timeout),
                '--source-audit', str(receipt), '--trace', str(trace)]
        if label == 'reserve_final':
            args.append('--reserve-answer-turn')
        started = monotonic()
        status = 'done'
        try:
            run_pilot(args, model_override=model_factory())
        except (UsageLimitExceeded, RunTimedOut) as exc:
            status = type(exc).__name__
        except SystemExit as exc:
            if exc.code != 2 or not receipt.is_file():
                raise
            status = 'incomplete_with_evidence'
        if _fingerprint(source, case, question) != fixed:
            raise RuntimeError('Source or compile database changed during an arm.')
        calls = json.loads(trace.read_text())
        summary['arms'][label] = {
            'status': status, 'wall_seconds': round(monotonic() - started, 2),
            'semantic_lookup_calls': sum(c['tool'] in SEMANTIC_LOOKUPS for c in calls),
            **verify(json.loads(receipt.read_text()), source, CASES[case]),
        }
        # Save after each arm so a second-arm failure doesn't erase the first result.
        (out/'summary.json').write_text(json.dumps(summary, indent=2) + '\n')
    return summary
