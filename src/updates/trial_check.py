"""Read ClinicalTrials.gov v2 and report candidates without editing published data."""
from __future__ import annotations
from datetime import datetime, timezone
from html import escape
import json
from pathlib import Path
import re
import time
from typing import Any

import requests

API_URL = 'https://clinicaltrials.gov/api/v2/studies'
FIELDS = 'NCTId|BriefTitle|Phase|StartDate|CompletionDate|PrimaryCompletionDate|OverallStatus|LeadSponsorName|LastUpdatePostDate|EnrollmentCount'
IMPORTANT_FIELDS = {'status', 'phases', 'primary_completion', 'completion', 'enrollment'}


def fetch_all_trials(*, session=None, timeout: float = 240) -> dict:
    """Follow nextPageToken until exhausted; fail on partial/malformed results.

    Official OpenAPI: https://clinicaltrials.gov/api/oas/v2
    Query parameters stay identical between pages except pageToken.
    """
    if timeout <= 0:
        raise ValueError('timeout must be positive')
    owned = session is None
    session = requests.Session() if owned else session
    deadline = time.monotonic() + timeout
    params = {'query.cond': 'Retinitis Pigmentosa', 'query.term': 'AREA[StudyType]Interventional',
              'fields': FIELDS, 'pageSize': 1000, 'format': 'json', 'countTotal': 'true'}
    studies = []; tokens = set(); total = None
    try:
        while True:
            for attempt in range(3):
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError('ClinicalTrials.gov fetch deadline exceeded')
                try:
                    response = session.get(API_URL, params=dict(params), timeout=min(30, remaining))
                    response.raise_for_status()
                    payload = response.json()
                    break
                except requests.RequestException:
                    if attempt == 2:
                        raise
                    time.sleep(min(.5 * (attempt + 1), max(0, deadline-time.monotonic())))
            if not isinstance(payload, dict) or not isinstance(payload.get('studies'), list):
                raise ValueError('Malformed ClinicalTrials.gov page')
            if total is None and 'totalCount' in payload:
                total = int(payload['totalCount'])
            studies.extend(payload['studies'])
            token = payload.get('nextPageToken')
            if not token:
                break
            if not isinstance(token, str) or token in tokens:
                raise ValueError('Repeated or invalid pagination token')
            tokens.add(token);params['pageToken'] = token
        ids = [study['protocolSection']['identificationModule']['nctId'] for study in studies]
        if not ids or len(ids) != len(set(ids)) or any(not isinstance(item, str) or not re.fullmatch(r'NCT\d{8}', item) for item in ids):
            raise ValueError('Invalid or duplicate trial identifiers')
        if total is not None and total != len(studies):
            raise ValueError('Incomplete ClinicalTrials.gov result set')
        return {'studies': studies, 'totalCount': len(studies)}
    finally:
        if owned:
            session.close()


def normalize_trials(snapshot: dict) -> dict[str, dict]:
    if not isinstance(snapshot, dict) or not isinstance(snapshot.get('studies'), list):
        raise ValueError('Malformed trial snapshot')
    result = {}
    for study in snapshot.get('studies', []):
        protocol = study['protocolSection']
        identity = protocol['identificationModule']
        status = protocol.get('statusModule', {})
        design = protocol.get('designModule', {})
        key = identity['nctId']
        if not isinstance(key, str) or not re.fullmatch(r'NCT\d{8}', key) or key in result:
            raise ValueError('Duplicate trial identifier in snapshot')
        result[key] = {
            'title': identity.get('briefTitle', ''),
            'status': status.get('overallStatus', ''),
            'phases': sorted(design.get('phases', [])),
            'start': status.get('startDateStruct', {}).get('date'),
            'completion': status.get('completionDateStruct', {}).get('date'),
            'primary_completion': status.get('primaryCompletionDateStruct', {}).get('date'),
            'enrollment': design.get('enrollmentInfo', {}).get('count'),
            'sponsor': protocol.get('sponsorCollaboratorsModule', {}).get('leadSponsor', {}).get('name', ''),
        }
    return result


def compare_trials(before: dict, after: dict) -> dict:
    a, b = normalize_trials(before), normalize_trials(after)
    if a and not b:
        raise ValueError('Empty response cannot replace a non-empty comparison baseline')
    changes = []
    for key in sorted(a.keys() | b.keys()):
        if key not in a:
            changes.append({'nct_id': key, 'type': 'added', 'important': True, 'fields': b[key]})
        elif key not in b:
            # Missing in a query is not proof that a study was terminated or deleted.
            changes.append({'nct_id': key, 'type': 'absent_from_query', 'important': True, 'fields': a[key]})
        else:
            fields = {field: {'old': a[key][field], 'new': b[key][field]}
                      for field in a[key] if a[key][field] != b[key][field]}
            if fields:
                known_changed = {field for field in fields if a[key][field] not in (None, '', [])}
                changes.append({'nct_id': key, 'type': 'updated', 'important': bool(known_changed & IMPORTANT_FIELDS), 'fields': fields})
    changes.sort(key=lambda item: (not item['important'], item['nct_id']))
    return {'baseline_count': len(a), 'current_count': len(b), 'changes': changes,
            'has_important_changes': any(c['important'] for c in changes)}


def latest_baseline(root: Path) -> Path:
    files = sorted(p for p in (root / 'data/raw/clinical_trials').glob('*.json')
                   if re.fullmatch(r'\d{8}(?:_\d{19}_[0-9a-f]{12})?', p.stem))
    if not files:
        raise FileNotFoundError('No cached clinical trial baseline')
    return files[-1]


def render_reports(result: dict, output: Path) -> None:
    output.mkdir(parents=True, exist_ok=True)
    (output/'report.json').write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n',encoding='utf-8')
    rows = []
    markdown = ['## 臨床試験の変更候補', '', f"確認日時: {result['checked_at']}", f"取得結果: {result['status']}", '',
                '登録情報の比較です。知識ベース・予測・公開ページへの反映はしていません。', '']
    if result['status'] != 'success':
        markdown.append('取得または検証が失敗しました。変更なしとは判定できません。')
    else:
        markdown.extend([f"比較元: {result['baseline']}",f"試験数: {result['baseline_count']} → {result['current_count']}",
                         f"変更候補: {len(result['changes'])}件 / 重要な変更: {sum(c['important'] for c in result['changes'])}件",''])
        for item in result['changes']:
            key = item['nct_id'];url='https://clinicaltrials.gov/study/'+key
            markdown.append(f"- [{key}]({url}): {item['type']}")
            label = '重要な変更候補' if item['important'] else '追加項目などの確認候補'
            rows.append(f'<details><summary>{label} — <a href="{escape(url, quote=True)}">{escape(key)}</a>: {escape(item["type"])}</summary><pre>{escape(json.dumps(item["fields"],ensure_ascii=False,indent=2))}</pre></details>')
    (output/'report.md').write_text('\n'.join(markdown)+'\n',encoding='utf-8')
    template = (Path(__file__).resolve().parents[2]/'templates/updates/trial_check.html').read_text()
    summary = '\n'.join(markdown[2:10])
    html = template.replace('<!-- CHECK_SUMMARY -->', '<p>'+escape(summary).replace('\n','<br>')+'</p>').replace('<!-- CHECK_CHANGES -->','\n'.join(rows))
    (output/'report.html').write_text(html,encoding='utf-8')


def run_check(root: Path, output: Path, *, fetcher=fetch_all_trials, baseline: Path | None=None) -> dict:
    """Keep authoritative files unchanged, including their confirmation dates."""
    root = Path(root).resolve();output = Path(output).resolve()
    # Candidate artifacts must stay outside authoritative input/output directories.
    if output == root or any(output.is_relative_to(root/p) for p in ('data','results','docs/public','src','config')):
        raise ValueError('Choose a separate candidate output directory, e.g. tmp/update-check')
    try:
        base = baseline or latest_baseline(root)
        before = json.loads(base.read_text(encoding='utf-8'))
        after = fetcher()
        comparison = compare_trials(before, after)
        result = {'status': 'success', 'checked_at': datetime.now(timezone.utc).isoformat(),
                  'baseline': base.name, 'source': API_URL, **comparison}
        output.mkdir(parents=True, exist_ok=True)
        (output/'snapshot.json').write_text(json.dumps(after,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    except (OSError, ValueError, KeyError, TypeError, TimeoutError, requests.RequestException) as error:
        result = {'status': 'failed', 'error_type': type(error).__name__, 'has_important_changes': False,
                  'checked_at': datetime.now(timezone.utc).isoformat()}
    render_reports(result, output)
    return result
