"""Captured AIME primary trace plus constructed native delegation contracts."""
import hashlib
import json
from pathlib import Path
import pytest
from alphadiana.results.artifacts import Artifacts
from alphadiana.harness.opencode.agent_session_evidence import read_sessions


def test_real_aime_native_message_ownership(tmp_path):
    capture=json.loads(Path('tests/fixtures/aime-opencode-native.json').read_text())
    record = capture["record"]
    prefix = "attempts/first/task"
    record['artifact_manifest']={'local_artifact_root':prefix,'files':{'opencode_output':prefix+'/opencode_output.jsonl','prompt_text':prefix+'/prompt.txt'}}
    path = tmp_path / "aime.jsonl"
    path.write_text(json.dumps(record) + "\n")
    source = Artifacts(path)
    root = source.artifact_root(record) / prefix
    root.mkdir(parents=True)
    (root/'opencode_output.jsonl').write_text('\n'.join(map(json.dumps,capture['events'])))
    (root/'prompt.txt').write_text(record['problem'])
    graph=source.information_flow(record)
    assert not graph['coverage']['diagnostics']
    assert graph['coverage']['behavior_counts']['model_response']==5
    assert graph['coverage']['behavior_counts']['tool_call']==4
    assert all(n.get('parent_id') for n in graph['nodes'] if n.get('kind')=='tool_call')


@pytest.fixture
def delegation(tmp_path):
    # Deliberately constructed: assertions validate parsing, not model behavior.
    record={'task_id':'math','problem':'Find 1+1','agent_name':'opencode','metadata':{'execution_id':'exec','session_id':'root'}}
    path = tmp_path / "run.jsonl"
    path.write_text(json.dumps(record) + "\n")
    source = Artifacts(path)
    sessions=[{'id':'root','parent_id':None},{'id':'child','parent_id':'root'}]
    messages=[{'id':'u','session_id':'root','data':{'role':'user'}},{'id':'m','session_id':'root','data':{'role':'assistant','agent':'coordinator','parentID':'u'}},{'id':'cu','session_id':'child','data':{'role':'user'}},{'id':'cm','session_id':'child','data':{'role':'assistant','agent':'solver','parentID':'cu'}}]
    def part(id,mid,sid,data):return {'id':id,'message_id':mid,'session_id':sid,'data':data}
    parts=[part('up','u','root',{'type':'text','text':'Find 1+1'}),part('call','m','root',{'type':'tool','callID':'call-1','tool':'task','state':{'status':'completed','input':{'prompt':'Find 1+1'},'output':'task_id: child\n<task_result>2</task_result>','metadata':{'sessionId':'child'}}}),part('cup','cu','child',{'type':'text','text':'Find 1+1'}),part('cmp','cm','child',{'type':'text','text':'2'})]
    bundle={'schema':'opencode_agent_sessions.v1','native_version':'1.3.2','result_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'execution_id':'exec','task_id':'math','sample_index':0,'root_session_id':'root','session':sessions,'message':messages,'part':parts}
    companion = path.with_suffix(".agent-sessions.json")
    companion.write_text(json.dumps(bundle))
    return source, record, bundle, companion


def test_explicit_native_delegation_and_return(delegation):
    source, record, _, _ = delegation
    graph = source.information_flow(record)
    events=[n for n in graph['nodes'] if n['type']=='behavior']
    assert len([n for n in events if n['kind']=='message_send'])==1
    assert len([n for n in events if n['kind']=='message_receive'])==1
    assert {n['agent_id'] for n in events if n.get('agent_id')}=={'root/coordinator','child/solver'}
    assert not any(e['source']=='tool:call-1:receive' and e['target']=='model:m' for e in graph['edges'])


@pytest.mark.parametrize('fault',['digest','execution','task','parent','duplicate','embedded_id','prompt'])
def test_reject_unbound_agent_export(delegation,fault):
    source,record,bundle,path=delegation
    if fault == "digest":
        bundle["result_sha256"] = "wrong"
    elif fault == "execution":
        bundle["execution_id"] = "other"
    elif fault == "task":
        bundle["task_id"] = "other"
    elif fault == "parent":
        bundle["session"][1]["parent_id"] = "stranger"
    elif fault == "duplicate":
        bundle["part"].append(bundle["part"][0])
    elif fault == "embedded_id":
        bundle["part"][0]["data"]["sessionID"] = "stranger"
    else:
        bundle["part"][0]["data"]["text"] = "unrelated"
    path.write_text(json.dumps(bundle))
    with pytest.raises(ValueError):
        read_sessions(source, record)


def test_child_session_without_exact_prompt_does_not_create_transfer(delegation):
    source, record, bundle, path = delegation
    bundle["part"][2]["data"]["text"] = "different prompt"
    path.write_text(json.dumps(bundle))
    graph=source.information_flow(record)
    assert not any(n.get('kind')=='message_send' for n in graph['nodes'])
    assert 'delegation_recipient_not_verified' in graph['coverage']['diagnostics']


def test_unidentified_child_does_not_inherit_parent_agent_identity(delegation):
    source,record,bundle,path=delegation
    bundle['message'].append({'id':'unknown-child','session_id':'child','data':{'role':'assistant','parentID':'cu'}})
    bundle['part'].append({'id':'unknown-part','session_id':'child','message_id':'unknown-child','data':{'type':'text','text':'another retained response'}})
    path.write_text(json.dumps(bundle))
    graph=source.information_flow(record)
    child=next(n for n in graph['nodes'] if n['id']=='model:unknown-child')
    assert 'agent_id' not in child and 'parent_id' not in child
