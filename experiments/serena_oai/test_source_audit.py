from pathlib import Path
from tempfile import TemporaryDirectory

from pydantic_ai.messages import ModelRequest, ModelResponse, ToolCallPart, ToolReturnPart

from source_audit import Anchor, collect, verify


def main():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root/'link.c').write_text('int unused;\nint trigger = 1;\nint done;\n')
        (root/'other.c').write_text('int unused;\nint trigger = 1;\n')
        key = (Anchor('implemented', 'link.c', 2, 'trigger = 1'),)

        def check(tool, args, result, *, outcome='success', citation='link.c:2', rid='call'):
            msgs = [ModelResponse(parts=[ToolCallPart(tool, args, tool_call_id='call')]),
                    ModelRequest(parts=[ToolReturnPart(tool,result,tool_call_id=rid,outcome=outcome)])]
            return verify(collect(msgs,citation),root,key)

        good = check('read_source_span', {'file':'link.c','first_line':2,'last_line':2},
                     'link.c:2: int trigger = 1;')
        assert good['verified_anchors'] == ['implemented'] and good['semantic_correctness'] == 'review_required'
        for tool, args, result, opts in [
            ('find_literal', {'text':'trigger'}, 'link.c:2: int trigger = 1;', {}),
            ('read_file', {'relative_path':'link.c','start_line':1}, 'int trigger = 1;', {'outcome':'failed'}),
            ('read_file', {'relative_path':'other.c','start_line':1}, 'int trigger = 1;', {}),
            ('read_file', {'relative_path':'link.c','start_line':0}, 'int trigger = 1;', {}),
            ('read_file', {'relative_path':'link.c','start_line':1}, 'int trigger = 2;', {}),
            ('read_file', {'relative_path':'link.c','start_line':1}, 'int trigger = 1;', {'rid':'wrong'}),
            ('read_file', {'relative_path':'link.c','start_line':1}, 'int trigger = 1;', {'citation':'link.c:3'}),
        ]:
            assert check(tool,args,result,**opts)['missing_anchors'] == ['implemented']
        assert check('read_file', {'relative_path':'link.c','start_line':1,'end_line':1},
                     'int trigger = 1;')['verified_anchors'] == ['implemented']
        assert not collect([],None)['completed']
    print('PASS: actual reads, exact lines, correct file, successful paired return and citation required.')


if __name__=='__main__':
    main()
