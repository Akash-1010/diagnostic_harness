"""Optional integration test: real Serena, scripted native model calls."""
import json
import os
import shutil
import tempfile
from pathlib import Path

from fastmcp.client import Client
from fastmcp.client.transports import StdioTransport
from pydantic_ai import capture_run_messages
from pydantic_ai.mcp import MCPToolset
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import FunctionModel
from pydantic_ai.usage import UsageLimits
from pydantic_deep import DeepAgentDeps, create_deep_agent

from final_turn import answer_due, install_final_instructions
from investigation_state import install_navigation_state
from source_audit import Anchor, collect, verify


def main():
    binary = shutil.which('serena')
    if not binary:
        raise SystemExit('Activate the Serena pilot environment first.')
    with tempfile.TemporaryDirectory(prefix='serena-native-') as directory:
        root = Path(directory).resolve()
        producer = root / 'producer.c'
        consumer = root / 'consumer.c'
        producer.write_text('int sample_value(void) { return 17; }\n')
        consumer.write_text('extern int sample_value(void);\nint take_value(void) { return sample_value(); }\n')
        (root / 'compile_commands.json').write_text(json.dumps([
            {'directory': str(root), 'file': str(p), 'arguments': ['cc', '-c', str(p)]}
            for p in (producer, consumer)
        ]))
        (root / '.serena').mkdir()
        (root / '.serena/project.yml').write_text(
            f'project_name: {root.name}\nlanguage_servers: [cpp]\nread_only: true\n')
        env = {k: v for k, v in os.environ.items() if not k.endswith(('_API_KEY', '_TOKEN', '_SECRET'))}
        env['SERENA_USAGE_REPORTING'] = 'false'
        transport = StdioTransport(binary, [
            'start-mcp-server', '--project', str(root), '--language-backend', 'LSP',
            '--mode', 'no-onboarding', '--agent-interface', 'tools',
            '--enable-web-dashboard', 'false', '--open-web-dashboard', 'false',
        ], env=env, cwd=str(root))
        toolset = MCPToolset(Client(transport, timeout=120)).filtered(
            lambda ctx, definition: definition.name in {'find_symbol', 'read_file'} and not answer_due(ctx))
        seen = []

        def scripted(messages, info):
            turn = len(seen)
            seen.append(info.instructions or '')
            if turn == 0:
                return ModelResponse(parts=[ToolCallPart('find_symbol', {'name_path_pattern': 'take_value'})])
            if turn == 1:
                assert 'not yet opened: consumer.c' in seen[-1], seen[-1]
                return ModelResponse(parts=[ToolCallPart('read_file', {'relative_path': 'consumer.c'})])
            assert 'targeted read: consumer.c' in seen[-1], seen[-1]
            assert not info.function_tools and 'Final answer turn' in seen[-1]
            assert any(p.tool_name == 'read_file' and 'return sample_value()' in str(p.content)
                       for m in messages for p in m.parts if isinstance(p, ToolReturnPart))
            return ModelResponse(parts=[TextPart('The source reference is consumer.c:2.')])

        agent = create_deep_agent(
            model=FunctionModel(scripted), mcp_servers=[toolset], include_filesystem=False,
            include_execute=False, include_subagents=False, include_skills=False,
            include_todo=False, include_memory=False, include_monitoring=False,
            include_history_archive=False, web_search=False, web_fetch=False,
            context_manager=False, cost_tracking=False,
        )
        install_navigation_state(agent, root)
        install_final_instructions(agent)
        with capture_run_messages() as messages:
            result = agent.run_sync('Find where the sample is consumed.', deps=DeepAgentDeps(),
                                    usage_limits=UsageLimits(request_limit=3))
        assert len(seen) == 3
        audit = verify(collect(messages, result.output), root,
                       (Anchor('consumer', 'consumer.c', 2, 'return sample_value()'),))
        assert audit['verified_anchors'] == ['consumer'], audit
        print('PASS: real Serena lead reached the next native turn and the source read resolved it.')


if __name__ == '__main__':
    main()
