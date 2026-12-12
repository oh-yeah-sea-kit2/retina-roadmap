import copy
import json
from pathlib import Path
import subprocess
from unittest.mock import Mock
import pytest
import requests
from src.updates.trial_check import fetch_all_trials, compare_trials, run_check
from src.updates.raw_snapshot import write_raw_snapshot


def study(key='NCT00000001',status='RECRUITING',phase='PHASE2'):
    return {'protocolSection':{'identificationModule':{'nctId':key,'briefTitle':'Test'},
            'statusModule':{'overallStatus':status},'designModule':{'phases':[phase]}}}


def response(payload):
    result=Mock();result.json.return_value=payload;return result


def test_all_pages_are_fetched_and_query_is_stable():
    session=Mock();session.get.side_effect=[response({'studies':[study()], 'totalCount':2,'nextPageToken':'next'}),
                                          response({'studies':[study('NCT00000002')]})]
    assert len(fetch_all_trials(session=session)['studies'])==2
    a,b=session.get.call_args_list
    assert 'pageToken' not in a.kwargs['params']
    assert b.kwargs['params']['pageToken']=='next'
    assert {k:v for k,v in a.kwargs['params'].items()}=={k:v for k,v in b.kwargs['params'].items() if k!='pageToken'}


@pytest.mark.parametrize('pages',[
    [{'studies':[study()], 'totalCount':2}],
    [{'studies':[study(),study()]}],
    [{'studies':[], 'totalCount':0}],
    [{'studies':[study()], 'nextPageToken':'repeat'}, {'studies':[], 'nextPageToken':'repeat'}],
    [{'unexpected':[]}],
])
def test_partial_duplicate_empty_and_malformed_data_fail(pages):
    session=Mock();session.get.side_effect=[response(p) for p in pages]
    with pytest.raises((ValueError,KeyError)):fetch_all_trials(session=session)


def test_retry_is_bounded_and_failure_propagates(monkeypatch):
    monkeypatch.setattr('src.updates.trial_check.time.sleep',lambda _:None)
    session=Mock();session.get.side_effect=requests.ConnectionError('unavailable')
    with pytest.raises(requests.ConnectionError):fetch_all_trials(session=session)
    assert session.get.call_count==3
    with pytest.raises(ValueError):fetch_all_trials(session=session,timeout=0)


def test_semantic_diff_status_changes_and_absence_is_not_termination():
    before={'studies':[study(),study('NCT00000002')]}
    after={'studies':[study(status='COMPLETED'),study('NCT00000003')]}
    result=compare_trials(before,after)
    assert {c['type'] for c in result['changes']}=={'added','updated','absent_from_query'}
    assert result['has_important_changes']
    assert compare_trials(before,copy.deepcopy(before))['changes']==[]
    with pytest.raises(ValueError):compare_trials(before,{'studies':[]})


def test_newly_available_fields_are_not_misreported_as_clinical_change():
    before={'studies':[study()]};after=copy.deepcopy(before)
    after['studies'][0]['protocolSection']['statusModule']['primaryCompletionDateStruct']={'date':'2027-01'}
    result=compare_trials(before,after)
    assert result['changes'] and not result['has_important_changes']


def test_check_only_writes_candidates_and_failure_preserves_snapshot(tmp_path):
    root=tmp_path/'root';raw=root/'data/raw/clinical_trials';raw.mkdir(parents=True)
    initial={'studies':[study()]};(raw/'20200101.json').write_text(json.dumps(initial))
    kb=root/'data/knowledge_base/last_check.json';kb.parent.mkdir(parents=True);kb.write_text('old success')
    output=root/'tmp/check'
    result=run_check(root,output,fetcher=lambda:{'studies':[study(status='COMPLETED')]})
    assert result['status']=='success' and kb.read_text()=='old success'
    snapshot=(output/'snapshot.json').read_bytes()
    def fail():raise requests.Timeout('timeout')
    result=run_check(root,output,fetcher=fail)
    assert result['status']=='failed'
    assert (output/'snapshot.json').read_bytes()==snapshot
    assert '変更なしとは判定できません' in (output/'report.html').read_text()
    assert kb.read_text()=='old success'
    with pytest.raises(ValueError):run_check(root,root/'data/candidates',fetcher=lambda:initial)


def test_raw_snapshots_are_immutable_and_same_content_is_reused(tmp_path):
    a=write_raw_snapshot(tmp_path,'20261104',{'a':1})
    assert a==write_raw_snapshot(tmp_path,'20261104',{'a':1})
    b=write_raw_snapshot(tmp_path,'20261104',{'a':2})
    assert b!=a and json.loads(a.read_text())=={'a':1}
    assert b==write_raw_snapshot(tmp_path,'20261104',{'a':2})
    assert len(list(tmp_path.glob('*.json')))==2


def test_cli_modes_do_not_run_unrequested_operations(tmp_path,monkeypatch):
    from scripts import update_latest_info as cli
    calls=[]
    monkeypatch.setattr(cli,'ROOT',tmp_path)
    monkeypatch.setattr(cli,'run_check',lambda *a,**kw: calls.append('check') or {'status':'success'})
    monkeypatch.setattr(cli,'run_pipeline',lambda mode,*a: calls.append(mode))
    assert cli.main(['check','--output-dir',str(tmp_path/'tmp/check')])==0
    assert calls==['check']
    assert cli.main(['quick'])==0 and calls==['check','quick']
    monkeypatch.setattr(cli,'run_check',lambda *a,**kw:{'status':'failed'})
    assert cli.main(['check'])==1


def test_full_fetch_failure_stops_generation_and_quick_only_rebuilds(tmp_path,monkeypatch):
    from scripts import update_latest_info as cli
    from src import fetch_trials, fetch_papers
    calls=[]
    monkeypatch.setattr(fetch_trials,'fetch_clinical_trials',lambda:None)
    monkeypatch.setattr(fetch_papers,'fetch_papers',lambda:calls.append('papers'))
    monkeypatch.setattr(cli.subprocess,'run',lambda *a,**kw:calls.append(a[0]))
    with pytest.raises(RuntimeError):cli.run_pipeline('full',tmp_path,1)
    assert calls==[]
    cli.run_pipeline('quick',tmp_path,1)
    assert len(calls)==5 and all('src.reporting.' in c[-1] for c in calls)


def test_versioned_raw_snapshot_dates_are_read(tmp_path,monkeypatch):
    from src.reporting import site_metadata
    monkeypatch.setattr(site_metadata,'PROJECT_ROOT',tmp_path)
    clinical=tmp_path/'data/raw/clinical_trials';literature=tmp_path/'data/raw/literature'
    clinical.mkdir(parents=True);literature.mkdir(parents=True)
    write_raw_snapshot(clinical,'20261104',{'v':1});write_raw_snapshot(clinical,'20261104',{'v':2})
    write_raw_snapshot(literature,'pubmed_20261104',{'v':1});write_raw_snapshot(literature,'pubmed_20261104',{'v':2})
    assert site_metadata._latest_snapshot_date('clinical_trials')=='2026-11-04'
    assert site_metadata._latest_snapshot_date('pubmed')=='2026-11-04'


def test_workflow_does_not_treat_failed_summary_as_success(tmp_path):
    import os
    import yaml
    workflow=yaml.safe_load(Path('.github/workflows/monthly-update-check.yml').read_text())
    steps=workflow['jobs']['monthly-update-check']['steps']
    step=next(s for s in steps if s.get('id')=='check_result')
    fake_bin=tmp_path/'bin';fake_bin.mkdir()
    fake=fake_bin/'uv'
    fake.write_text('#!/bin/sh\nprintf "📊 更新チェック結果サマリー\\n重要な更新: 1件\\n"\nexit "$TEST_EXIT"\n')
    fake.chmod(0o755)
    for code,expected in [('0','true'),('1','false')]:
        output=tmp_path/('output-'+code)
        result=subprocess.run(['bash','-e','-c',step['run']],cwd=tmp_path,
              env={**os.environ,'PATH':str(fake_bin)+':'+os.environ['PATH'],'GITHUB_OUTPUT':str(output),'TEST_EXIT':code},
              capture_output=True,text=True,timeout=10)
        assert result.returncode==0,result.stderr
        assert 'check_success='+expected in output.read_text()
    assert any('upload-artifact@cf430' in s.get('uses','') for s in steps)
    assert any(s.get('name')=='Fail when a source check failed' for s in steps)
