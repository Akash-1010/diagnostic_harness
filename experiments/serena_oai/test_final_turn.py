"""Scripted control tests for the native final-turn reservation."""
import asyncio

from pydantic_ai import Agent, Tool, UsageLimits, capture_run_messages
from pydantic_ai.exceptions import RunTimedOut
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models.function import FunctionModel

from final_turn import install_final_instructions, keep_investigation_tool, partial_report


def source_span(file: str, first_line: int, last_line: int) -> str:
    return f'{file}:{first_line}: int value = 1;'


def test_reserved_turn():
    seen = []
    def scripted(messages, info):
        seen.append(len(info.function_tools))
        if len(seen) < 3:
            assert 'Final answer turn' not in (info.instructions or '')
            return ModelResponse(parts=[ToolCallPart('read_source_span', {
                'file':'fixture.c','first_line':len(seen),'last_line':len(seen)})])
        assert 'Final answer turn' in info.instructions
        assert not info.function_tools
        return ModelResponse(parts=[TextPart('Observed fixture.c:1; other questions remain unresolved.')])
    a = Agent(FunctionModel(scripted), tools=[Tool(source_span, name='read_source_span',
                                                        prepare=keep_investigation_tool)])
    install_final_instructions(a)
    result = a.run_sync('Find evidence.', usage_limits=UsageLimits(request_limit=3))
    assert seen == [1,1,0] and result.usage.requests == 3 and 'fixture.c:1' in result.output


async def test_timeout_receipt():
    seen = []
    async def scripted(messages, info):
        seen.append(1)
        if len(seen) == 1:
            return ModelResponse(parts=[ToolCallPart('read_source_span', {
                'file':'fixture.c','first_line':1,'last_line':1})])
        await asyncio.sleep(1.0)
        return ModelResponse(parts=[TextPart('must not finish')])
    a = Agent(FunctionModel(scripted), tools=[Tool(source_span, name='read_source_span')])
    with capture_run_messages() as messages:
        try:
            await a.run('Find evidence.', timeout=0.35)
        except RunTimedOut:
            partial = partial_report(messages, 'time limit reached')
            assert 'Incomplete:' in partial and 'fixture.c:1: int value = 1;' in partial, partial
            assert 'not a verified conclusion' in partial
        else:
            raise AssertionError('Expected a timeout')


if __name__ == '__main__':
    test_reserved_turn()
    asyncio.run(test_timeout_receipt())
    print('PASS: final request has no tools; a real timeout preserves captured source receipts.')
