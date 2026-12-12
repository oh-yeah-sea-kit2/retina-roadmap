from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import pytest
from src.updates.manager import Stage, UpdateManager, file_changes, program_changes


def fixture_manager(tmp_path):
    (tmp_path/'source').mkdir()
    (tmp_path/'source/input.txt').write_text('one')
    script=tmp_path/'step.py'
    script.write_text('''from pathlib import Path
import sys
source,target=sys.argv[1:]
Path(target).parent.mkdir(parents=True,exist_ok=True)
Path(target).write_text(Path(source).read_text())
with Path('ran.txt').open('a') as log: log.write(target+'\\n')
''')
    stages=(Stage('first', ('source/*.txt','step.py'), ('output/a.txt',),
                  ((sys.executable,'step.py','source/input.txt','output/a.txt'),)),
            Stage('second', ('output/a.txt','step.py'), ('output/b.txt',),
                  ((sys.executable,'step.py','output/a.txt','output/b.txt'),), ('first',)))
    return UpdateManager(tmp_path,stages,timeout=3)


def test_read_only_plan_and_second_run_does_nothing(tmp_path):
    manager=fixture_manager(tmp_path)
    assert manager.plan()['second']['needed']
    assert not manager.cache.exists()
    assert manager.run()['status']=='success'
    original=(tmp_path/'ran.txt').read_text()
    mtimes={f:f.stat().st_mtime_ns for f in [manager.cache/'state.json', manager.cache/'history.json', tmp_path/'output/b.txt']}
    assert not any(s['needed'] for s in manager.plan().values())
    assert manager.run()['status']=='no_changes'
    assert (tmp_path/'ran.txt').read_text()==original
    assert all(f.stat().st_mtime_ns==t for f,t in mtimes.items())


def test_same_size_same_mtime_content_change_propagates(tmp_path):
    manager=fixture_manager(tmp_path);manager.run()
    source=tmp_path/'source/input.txt';previous=source.stat()
    source.write_text('two');os.utime(source, ns=(previous.st_atime_ns,previous.st_mtime_ns))
    assert manager.plan()['first']['needed']
    result=manager.run()
    assert [s['name'] for s in result['stages']]==['first','second']
    assert (tmp_path/'output/b.txt').read_text()=='two'


def test_touch_does_not_recompute_and_unchanged_outputs_stop_propagation(tmp_path):
    manager=fixture_manager(tmp_path);manager.run()
    (tmp_path/'source/input.txt').touch()
    assert manager.run()['status']=='no_changes'
    (tmp_path/'output/a.txt').write_text('corrupt')
    assert [s['name'] for s in manager.run()['stages']]==['first']
    (tmp_path/'output/b.txt').unlink()
    assert [s['name'] for s in manager.run()['stages']]==['second']


def test_added_and_deleted_inputs_and_command_change(tmp_path):
    manager=fixture_manager(tmp_path);manager.run()
    extra=tmp_path/'source/extra.txt';extra.write_text('new')
    assert manager.plan()['first']['needed']
    manager.run();extra.unlink()
    assert manager.plan()['first']['needed']
    manager.run()
    first=manager.stages[0]
    altered=Stage(first.name,first.inputs,first.outputs,first.commands+((sys.executable,'-c','pass'),))
    assert UpdateManager(tmp_path,(altered,manager.stages[1])).plan()['first']['needed']


@pytest.mark.parametrize('command',[(sys.executable,'-c','raise SystemExit(4)'),
                                    (sys.executable,'-c','import time;time.sleep(10)'),
                                    (sys.executable,'-c','pass')])
def test_failure_timeout_and_missing_output_never_cached(tmp_path, command):
    manager=UpdateManager(tmp_path,(Stage('bad',(),('missing.txt',),(command,)),),timeout=.15)
    result=manager.run()
    assert result['status']=='failed'
    assert manager.plan()['bad']['needed']
    assert manager._state()['stages']=={}
    assert result['stages'][0]['duration_seconds']<3


def test_failed_stage_resumes_without_redoing_success(tmp_path):
    manager=fixture_manager(tmp_path)
    second=manager.stages[1]
    bad=Stage(second.name,second.inputs,second.outputs,((sys.executable,'-c','raise SystemExit(1)'),),second.dependencies)
    assert UpdateManager(tmp_path,(manager.stages[0],bad)).run()['status']=='failed'
    result=manager.run()
    assert [s['name'] for s in result['stages']]==['second']


def test_diff_and_program_changes_are_structured_and_html_escaped(tmp_path):
    key='data/knowledge_base/clinical_programs.json'
    old={key:{'sha256':'old','text':json.dumps({'programs':{'P':{'status':'old'}}})}}
    new={key:{'sha256':'new','text':json.dumps({'programs':{'P':{'status':'<script>bad</script>'},'Q':{'current_phase':'Phase 1'}}})}}
    events=program_changes(old,new)
    assert {e['type'] for e in events}=={'program_update','new_program'}
    diff=file_changes(old,new)
    assert '--- before/' in diff[0]['diff'] and '+++ after/' in diff[0]['diff']
    history={'update_log':[{'timestamp':'2026-11-04','status':'success','stages':[], 'files':diff,'program_changes':events}]}
    output=UpdateManager(tmp_path,()).write_report(history).read_text()
    assert '<script>bad</script>' not in output
    assert '&lt;script&gt;bad&lt;/script&gt;' in output


def test_stale_and_bad_dependency_order(tmp_path):
    manager=fixture_manager(tmp_path)
    assert manager.is_stale('missing',7)
    assert not manager.is_stale('source/input.txt',7)
    assert manager.is_stale('source/input.txt',7,datetime(2100,1,1,tzinfo=timezone.utc))
    with pytest.raises(ValueError):UpdateManager(tmp_path,tuple(reversed(manager.stages)))


def test_default_dependencies_exclude_generated_metadata_and_include_raw_snapshots():
    manager=UpdateManager()
    simulation=manager.snapshot(manager.stages[1].inputs,inputs=True)
    reports=manager.snapshot(manager.stages[2].inputs,inputs=True)
    assert 'data/knowledge_base/site_metadata.json' not in simulation
    assert 'data/knowledge_base/site_metadata.json' not in reports
    assert 'docs/content/main/index.md' not in reports
    assert any(p.startswith('data/raw/clinical_trials/') for p in reports)
    assert any(p.startswith('data/raw/literature/') for p in reports)


def test_fresh_checkout_does_not_make_old_sources_current(tmp_path):
    (tmp_path/'data/raw/clinical_trials').mkdir(parents=True)
    (tmp_path/'data/raw/clinical_trials/20200101.json').write_text('{}')
    (tmp_path/'data/knowledge_base').mkdir(parents=True)
    (tmp_path/'data/knowledge_base/clinical_programs.json').write_text('{"last_updated":"2020-01-01"}')
    result=UpdateManager(tmp_path,()).check_updates_needed()
    assert result['clinical_trials'] and result['knowledge_base']


def test_same_worktree_parallel_run_is_rejected(tmp_path):
    import fcntl
    manager=fixture_manager(tmp_path)
    manager.cache.mkdir()
    with (manager.cache/'run.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        with pytest.raises(RuntimeError,match='Another update'):
            manager.run()
