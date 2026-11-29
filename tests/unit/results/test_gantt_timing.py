"""Gantt intervals follow explicit clocks and exclude nested parents from overlap."""
import pytest
from alphadiana.results.inspection.timing import graph_timing
from alphadiana.harness.opencode.event_evidence import apply_native_interval

def node(id,start,duration,clock='clock',**extra):return dict(id=id,type='behavior',kind='tool_call',label=id,started_at=start,duration_sec=duration,clock_domain=clock,**extra)
def graph(nodes,edges=None):return {'nodes':nodes,'edges':edges or []}
def test_nested_parent_span_is_displayed_but_not_parallel_work():
    result=graph_timing(graph([node('turn',0,10),node('tool',2,4)],[{'source':'turn','target':'tool','kind':'contains'}]))
    assert len(result['timeline'][0]['rows'])==2
    assert result['timeline'][0]['rows'][0]['is_context'] is True
    assert result['intervals'][0]['max_concurrency']==1
    assert result['intervals'][0]['work_sec']==4

def test_real_parallel_windows_and_boundary_touching_are_distinct():
    result=graph_timing(graph([node('a',0,5),node('b',2,4),node('c',6,2)]))
    stats=result['intervals'][0]
    assert stats['max_concurrency']==2
    overlap=[s for s in stats['segments'] if s['count']>1]
    assert overlap==[{'started_at':2,'ended_at':5,'count':2,'node_ids':['a','b']}]
    assert stats['active_sec']==8

def test_different_clocks_never_form_parallel_intervals():
    result=graph_timing(graph([node('a',0,5,'one'),node('b',0,5,'two')]))
    assert len(result['timeline'])==2
    assert all(s['max_concurrency']==1 for s in result['intervals'])

def test_missing_clock_or_disagreeing_endpoint_remains_unplaced():
    result=graph_timing(graph([node('missing',0,5,None),node('conflict',0,5,ended_at=99)]))
    assert result['timeline']==[] and result['intervals']==[]
    assert len(result['unplaced_intervals'])==2

def test_zero_length_interval_is_a_point_not_parallel_work():
    result=graph_timing(graph([node('zero',3,0)]))
    assert result['timeline'][0]['rows'][0]['duration_sec']==0
    assert result['intervals'][0]['max_concurrency']==0

@pytest.mark.parametrize('start,end',[(100,50),(True,100),(1,float('nan')),(None,100)])
def test_invalid_native_clock_does_not_get_a_duration(start,end):
    event = {}
    apply_native_interval(
        event, start, end, {"sha256": "captured"}, "native_tool_execution"
    )
    assert 'started_at' not in event and 'duration_sec' not in event

def test_native_millisecond_clock_and_scope_are_preserved():
    event = {}
    apply_native_interval(
        event, 1000, 1250, {"sha256": "captured"}, "native_tool_execution"
    )
    assert event['duration_sec']==.25 and event['clock_domain'].endswith('captured')
    assert event['timing_scope']=='native_tool_execution'
