from pydantic_ai.messages import ModelResponse, ToolCallPart
from pydantic_ai.models.function import FunctionModel

from improvement_loop import Policy, Proposal, Score, compare, experiment, model_proposer

PASS = frozenset({'producer', 'consumer'})
BASE = Policy()
CHANGE = Proposal(knob='semantic_hint', enabled=True, reason='Disambiguate symbol matches.')


def main():
    dev = ('dev-a', 'dev-b')
    held = ('held-a', 'held-b')
    seen = []

    def propose(policy):
        assert policy == BASE
        return CHANGE

    def run(mode):
        def evaluate(policy, case):
            seen.append((policy, case))
            if not policy.semantic_hint:
                return Score(PASS, 10)
            if mode == 'miss' and case in held:
                return Score(frozenset({'producer'}), 2)
            if mode == 'tie':
                return Score(PASS, 9)
            return Score(PASS, 7)
        return experiment(BASE, propose, evaluate, development=dev, holdout=held)

    assert run('miss').disposition == 'reject'     # faster but lost evidence
    seen.clear()
    assert run('tie').disposition == 'reject'      # small fluctuation
    assert all(case in dev for _, case in seen)   # no holdout spent on failed dev
    good = run('win')
    assert good.disposition == 'review' and BASE.semantic_hint is False
    assert compare([Score(PASS, 10)], [Score(PASS, 3, unsupported=1)])[0] is False
    assert compare([Score(PASS, 10)], [Score(PASS, 3, completed=False)])[0] is False
    try:
        Proposal(knob='execute_shell', enabled=True, reason='out of scope')
    except ValueError:
        pass
    else:
        raise AssertionError('Unapproved knob accepted.')
    calls = []
    def scripted(messages, info):
        calls.append(len(info.function_tools))
        assert len(info.output_tools) == 1
        return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, CHANGE.model_dump())])
    assert model_proposer(FunctionModel(scripted), 'No semantic lookups in dev runs.', BASE) == CHANGE
    assert calls == [0]
    assert experiment(BASE, lambda _: Proposal(knob='lead_tracking', enabled=True, reason='No change'),
                      lambda *_: (_ for _ in ()).throw(AssertionError('No-op evaluated')),
                      development=dev, holdout=held).reason == 'no setting changed'
    print('PASS: no-op changes, weak gains, missing evidence, and unsupported actions cannot advance.')


if __name__ == '__main__':
    main()
