"""SHA256-based local pipeline. No network fetches or knowledge-base edits."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import difflib
import fcntl
import hashlib
from html import escape
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
REPORT_PATH = 'docs/public/update_report.html'


@dataclass(frozen=True)
class Stage:
    name: str
    inputs: tuple[str, ...]
    outputs: tuple[str, ...]
    commands: tuple[tuple[str, ...], ...]
    dependencies: tuple[str, ...] = ()


def default_stages() -> tuple[Stage, ...]:
    def command(module: str) -> tuple[str, ...]:
        return (sys.executable, '-m', module)
    return (
        Stage('parameters', ('data/processed/clinical_trials.parquet', 'config/simulation_params.yaml',
                             'src/ingest/**/*.py'),
              ('data/processed/parameters.yaml',), (command('src.ingest.parameters'),)),
        Stage('simulation', ('data/processed/clinical_trials.parquet', 'data/processed/parameters.yaml',
                             'data/knowledge_base/clinical_programs.json', 'config/simulation_params.yaml', 'src/sim/**/*.py',
                             'src/reporting/message_design.py'),
              ('results/forecasts.csv', 'results/sensitivity_analysis.csv', 'results/arrival_probability.json',
               'results/figs/CDF.png', 'results/figs/tornado.png', 'results/figs/waterfall.png'),
              (command('src.sim.timeline_sim'),), ('parameters',)),
        Stage('reports', ('data/processed/*', 'data/knowledge_base/*.json',
                          'data/raw/clinical_trials/*.json', 'data/raw/literature/*.json',
                          'results/*.csv', 'results/arrival_probability.json', 'results/figs/*',
                          'src/reporting/**/*.py', 'docs/content/**/*.md', 'templates/**/*',
                          'docs/public/css/*', 'docs/public/js/*'),
              tuple('docs/public/' + name + '.html' for name in (
                  'index', 'report', 'faq', 'accessible_summary', 'japan_action_guide',
                  'updates', 'reality_and_actions', 'regional_approval_timeline',
                  'simulation_methodology', 'detailed_analysis', 'disclaimer', 'medical_info', 'patient_guide'))
              + ('docs/content/main/index.md', 'data/knowledge_base/site_metadata.json'),
              tuple(command('src.reporting.' + name) for name in (
                  'build_report', 'build_updates_page', 'build_action_guide_html',
                  'convert_md_to_html', 'build_static_pages')), ('simulation',)),
    )


def _atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    temporary.replace(path)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _content(files: dict[str, dict]) -> dict[str, str]:
    return {name: info['sha256'] for name, info in files.items()}


def file_changes(old: dict[str, dict], new: dict[str, dict]) -> list[dict]:
    changes = []
    for name in sorted(old.keys() | new.keys()):
        before, after = old.get(name), new.get(name)
        if (before or {}).get('sha256') == (after or {}).get('sha256'):
            continue
        item = {'path': name, 'type': 'added' if before is None else 'deleted' if after is None else 'modified',
                'old_sha256': (before or {}).get('sha256'), 'new_sha256': (after or {}).get('sha256')}
        if 'text' in (before or {}) or 'text' in (after or {}):
            item['diff'] = ''.join(difflib.unified_diff(
                (before or {}).get('text', '').splitlines(keepends=True),
                (after or {}).get('text', '').splitlines(keepends=True),
                fromfile='before/' + name, tofile='after/' + name))
        changes.append(item)
    return changes


def program_changes(old: dict[str, dict], new: dict[str, dict]) -> list[dict]:
    key = 'data/knowledge_base/clinical_programs.json'
    if not old.get(key, {}).get('text'):
        return []  # The first run establishes the comparison baseline.
    before = json.loads(old[key]['text']).get('programs', {})
    after = json.loads(new.get(key, {}).get('text', '{}')).get('programs', {})
    events = []
    for program_id in sorted(before.keys() | after.keys()):
        a, b = before.get(program_id, {}), after.get(program_id, {})
        if a == b:
            continue
        events.append({'program_id': program_id,
                       'type': 'new_program' if program_id not in before else 'removed_program' if program_id not in after else 'program_update',
                       'changes': {field: {'old': a.get(field), 'new': b.get(field)}
                                   for field in sorted(a.keys() | b.keys()) if a.get(field) != b.get(field)}})
    return events


class UpdateManager:
    def __init__(self, root: Path = PROJECT_ROOT, stages: tuple[Stage, ...] | None = None,
                 cache_dir: Path | None = None, timeout: float = 600):
        self.root = Path(root).resolve()
        self.stages = default_stages() if stages is None else stages
        self.cache = Path(cache_dir) if cache_dir is not None else self.root / '.update-cache'
        self.timeout = timeout
        if timeout <= 0:
            raise ValueError('timeout must be positive')
        seen = set()
        for stage in self.stages:
            if stage.name in seen or not set(stage.dependencies) <= seen:
                raise ValueError('Stages must be unique and in dependency order')
            seen.add(stage.name)

    def _state(self) -> dict:
        path = self.cache / 'state.json'
        if not path.exists():
            return {'version': 1, 'stages': {}}
        state = json.loads(path.read_text(encoding='utf-8'))
        if state.get('version') != 1 or not isinstance(state.get('stages'), dict):
            raise ValueError('Invalid update cache; inspect it before rebuilding')
        return state

    def snapshot(self, patterns: tuple[str, ...], *, inputs: bool = False) -> dict[str, dict]:
        result = {}
        for pattern in patterns:
            for path in sorted(self.root.glob(pattern)):
                if not path.is_file() or path.is_symlink() or not path.resolve().is_relative_to(self.root) or '__pycache__' in path.parts:
                    continue
                relative = path.relative_to(self.root).as_posix()
                if relative == REPORT_PATH or (inputs and relative in (
                    'docs/content/main/index.md', 'data/knowledge_base/site_metadata.json')):
                    continue
                body = path.read_bytes()
                result[relative] = {'sha256': hashlib.sha256(body).hexdigest(),
                                    'mtime_ns': path.stat().st_mtime_ns, 'size': len(body)}
                # Store diffs of public data only. Source/config contents may contain secrets.
                if relative.startswith(('data/knowledge_base/', 'results/')) and path.suffix in ('.json', '.csv'):
                    result[relative]['text'] = body.decode('utf-8')
        return result

    def _stage_status(self, stage: Stage, state: dict) -> tuple[list[str], dict, dict]:
        inputs = self.snapshot(stage.inputs + ('requirements.txt', 'src/updates/**/*.py'), inputs=True)
        outputs = self.snapshot(stage.outputs)
        previous = state['stages'].get(stage.name)
        reasons = []
        if previous is None:
            reasons.append('初回実行')
        else:
            if previous.get('commands') != [list(command) for command in stage.commands]:
                reasons.append('実行コマンド変更')
            if previous.get('context', {}) != self._context(stage):
                reasons.append('計算基準日の変更')
            if _content(previous['inputs']) != _content(inputs):
                reasons.append('入力の内容・ファイル構成変更')
            if _content(previous['outputs']) != _content(outputs):
                reasons.append('出力の変更・欠落')
        return reasons, inputs, outputs

    @staticmethod
    def _context(stage: Stage) -> dict:
        return {'as_of': date.today().isoformat()} if stage.name == 'simulation' else {}

    def plan(self) -> dict:
        """Read-only: content checks plus conditional downstream impact."""
        state = self._state()
        impacted = set()
        result = {}
        for stage in self.stages:
            reasons, _, _ = self._stage_status(stage, state)
            dependencies = sorted(set(stage.dependencies) & impacted)
            if reasons or dependencies:
                impacted.add(stage.name)
            result[stage.name] = {'needed': bool(reasons or dependencies), 'reasons': reasons,
                                  'upstream_impact': dependencies}
        return result

    def is_stale(self, pattern: str, days: int, now: datetime | None = None) -> bool:
        files = self.snapshot((pattern,))
        if not files:
            return True
        newest = max(info['mtime_ns'] for info in files.values()) / 1e9
        return datetime.fromtimestamp(newest, timezone.utc) < (now or datetime.now(timezone.utc)) - timedelta(days=days)

    def check_updates_needed(self) -> dict[str, bool]:
        plan = self.plan()
        raw_dates = [p.stem for p in (self.root / 'data/raw/clinical_trials').glob('*.json')
                     if len(p.stem) == 8 and p.stem.isdigit()]
        clinical_date = datetime.strptime(max(raw_dates), '%Y%m%d').date() if raw_dates else None
        kb_path = self.root / 'data/knowledge_base/clinical_programs.json'
        kb_date = date.fromisoformat(json.loads(kb_path.read_text())['last_updated'][:10]) if kb_path.exists() else None
        return {
            'clinical_trials': clinical_date is None or (date.today() - clinical_date).days >= 7,
            'knowledge_base': kb_date is None or (date.today() - kb_date).days >= 30,
            'parameters': plan.get('parameters', {}).get('needed', False),
            'reports': plan.get('reports', {}).get('needed', False),
        }

    def run(self, force: bool = False) -> dict:
        self.cache.mkdir(parents=True, exist_ok=True)
        with (self.cache / 'run.lock').open('a') as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as error:
                raise RuntimeError('Another update is running in this worktree') from error
            return self._run_locked(force)

    def _run_locked(self, force: bool) -> dict:
        state = self._state()
        history_path = self.cache / 'history.json'
        history = json.loads(history_path.read_text()) if history_path.exists() else {'update_log': []}
        if not (self.root / REPORT_PATH).exists():
            self.write_report(history)
        event = {'timestamp': _now(), 'next_check_at': (datetime.now(timezone.utc) + timedelta(days=3)).isoformat(),
                 'status': 'success', 'stages': [], 'files': [], 'program_changes': []}
        for stage in self.stages:
            reasons, inputs, outputs = self._stage_status(stage, state)
            if not reasons and not force:
                continue
            previous = state['stages'].get(stage.name, {'inputs': {}, 'outputs': {}})
            entry = {'name': stage.name, 'reasons': reasons, 'status': 'running'}
            event['stages'].append(entry)
            print(f'開始: {stage.name}', file=sys.stderr, flush=True)
            started = time.monotonic()
            log_path = self.cache / 'logs' / f'{stage.name}.log'
            log_path.parent.mkdir(parents=True, exist_ok=True)
            try:
                with log_path.open('w') as log:
                    for command in stage.commands:
                        remaining = self.timeout - (time.monotonic() - started)
                        if remaining <= 0:
                            raise subprocess.TimeoutExpired(command, self.timeout)
                        subprocess.run(command, cwd=self.root, env={**os.environ, 'PYTHONPATH': str(self.root)},
                                       stdout=log, stderr=subprocess.STDOUT, timeout=remaining, check=True)
                after_inputs = self.snapshot(stage.inputs + ('requirements.txt', 'src/updates/**/*.py'), inputs=True)
                after_outputs = self.snapshot(stage.outputs)
                for pattern in stage.outputs:
                    if pattern != REPORT_PATH and not any(p.is_file() for p in self.root.glob(pattern)):
                        raise RuntimeError(f'Missing stage output: {pattern}')
                state['stages'][stage.name] = {'completed_at': _now(), 'commands': [list(c) for c in stage.commands],
                                              'context': self._context(stage), 'inputs': after_inputs, 'outputs': after_outputs}
                _atomic_json(self.cache / 'state.json', state)
                event['files'].extend(file_changes(previous['inputs'], inputs))
                event['files'].extend(file_changes(previous['outputs'], after_outputs))
                event['program_changes'].extend(program_changes(previous['inputs'], inputs))
                entry['status'] = 'success'
            except (OSError, subprocess.SubprocessError, RuntimeError) as error:
                entry['status'] = 'failed'
                entry['error'] = type(error).__name__
                event['status'] = 'failed'
                # A partially written output is never cached as a successful run.
                state['stages'].pop(stage.name, None)
                _atomic_json(self.cache / 'state.json', state)
            finally:
                entry['duration_seconds'] = round(time.monotonic() - started, 3)
                print(f"終了: {stage.name} / {entry['status']} / {entry['duration_seconds']}秒", file=sys.stderr, flush=True)
            if entry['status'] == 'failed':
                break
        if not event['stages']:
            return {**event, 'status': 'no_changes'}
        # The same input can be read by multiple stages. Keep one audit entry per change.
        event['files'] = list({(c['path'], c['old_sha256'], c['new_sha256']): c for c in event['files']}.values())
        event['program_changes'] = list({json.dumps(c, sort_keys=True): c for c in event['program_changes']}.values())
        history['update_log'].append(event)
        _atomic_json(history_path, history)
        self.write_report(history)
        return event

    def write_report(self, history: dict) -> Path:
        template = (PROJECT_ROOT / 'templates/updates/report.html').read_text(encoding='utf-8')
        rows = []
        for event in reversed(history['update_log']):
            stages = ', '.join(f"{s['name']}: {s['status']} ({s['duration_seconds']}秒)" for s in event['stages'])
            files = ''.join(f"<li>{escape(c['path'])}: {escape(c['type'])}<pre>{escape(c.get('diff', '内容はSHA256で記録'))}</pre></li>" for c in event['files'])
            programs = ''.join(f"<li>{escape(c['program_id'])}: {escape(c['type'])}<pre>{escape(json.dumps(c['changes'], ensure_ascii=False, indent=2))}</pre></li>" for c in event['program_changes'])
            next_check = escape(event.get('next_check_at', '未記録'))
            rows.append(f"<article><h2>{escape(event['timestamp'])} — {escape(event['status'])}</h2><p>{escape(stages)}</p><p>変更ファイル {len(event['files'])}件 / プログラム変更 {len(event['program_changes'])}件</p><p>次の確認推奨: {next_check}</p><details><summary>プログラムの変更</summary><ul>{programs}</ul></details><details><summary>変更ファイルとunified diff</summary><ul>{files}</ul></details></article>")
        result = template.replace('<!-- UPDATE_EVENTS -->', '\n'.join(rows))
        target = self.root / REPORT_PATH
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(result, encoding='utf-8')
        return target
