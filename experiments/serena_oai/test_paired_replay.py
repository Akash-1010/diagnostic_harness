"""Full runner regression with real Serena and scripted model decisions."""
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models.function import FunctionModel

from paired_replay import run_pair

SOURCE_FILE = 'openair1/SCHED_NR_UE/fapi_nr_ue_l1.c'


def main():
    if len(sys.argv) != 2:
        raise SystemExit('Supply the pinned public OAI checkout with a compile database.')
    source = Path(sys.argv[1])
    factories = []
    def factory():
        steps = []
        factories.append(steps)
        def scripted(messages, info):
            steps.append([tool.name for tool in info.function_tools])
            if len(steps) == 1:
                return ModelResponse(parts=[ToolCallPart('find_symbol', {
                    'name_path_pattern':'nr_ue_scheduled_response_ul',
                    'relative_path':SOURCE_FILE})])
            if len(steps) == 2 or info.function_tools:
                return ModelResponse(parts=[ToolCallPart('read_source_span', {
                    'file':SOURCE_FILE, 'first_line':320, 'last_line':354})])
            return ModelResponse(parts=[TextPart(
                f'Fixture: config and copy guards at {SOURCE_FILE}:327–340; '
                f'state transitions are outside the payload guard ({SOURCE_FILE}:348–351).')])
        return FunctionModel(scripted)
    with TemporaryDirectory() as base:
        summary = run_pair(source, Path(base)/'pair', 'pusch-handoff', 'scripted',
                           factory, requests=3, timeout=90)
        off = summary['arms']['baseline']
        on = summary['arms']['reserve_final']
        assert not off['completed'] and off['status']=='UsageLimitExceeded', off
        assert on['completed'] and len(on['verified_anchors']) == 6, on
        assert off['semantic_lookup_calls'] == on['semantic_lookup_calls'] == 1
        assert len(factories)==2 and factories[0][-1] and not factories[1][-1]
        assert on['semantic_correctness'] == 'review_required'
        print('PASS: same-budget pair used real Serena; reserved arm delivered six cited source anchors.')
        print('Scripted model choices, not a live model result.')


if __name__ == '__main__':
    main()
