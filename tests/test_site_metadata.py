"""情報確認日とHTML生成日を混同しない。"""
import json
from datetime import datetime, timezone

import pytest

from src.reporting import site_metadata as meta
from src.reporting.build_landing_page import generate_html


@pytest.fixture
def metadata_files(tmp_path, monkeypatch):
    monkeypatch.setattr(meta, 'PROJECT_ROOT', tmp_path)
    monkeypatch.setattr(meta, 'METADATA_PATH', tmp_path / 'metadata.json')
    monkeypatch.setattr(meta, 'LAST_CHECK_PATH', tmp_path / 'check.json')
    monkeypatch.setattr(meta, 'KNOWLEDGE_BASE_PATH', tmp_path / 'kb.json')
    meta.KNOWLEDGE_BASE_PATH.write_text(json.dumps({'last_updated': '2026-09-01'}))
    for kind, filename in [('clinical_trials', '20260902.json'), ('literature', 'pubmed_20260903.json')]:
        directory = tmp_path / 'data/raw' / kind
        directory.mkdir(parents=True)
        (directory / filename).write_text('{}')
    return tmp_path


def test_rebuild_retains_distinct_data_dates(metadata_files):
    meta.LAST_CHECK_PATH.write_text(json.dumps({
        'check_type': 'manual_primary_source_verification', 'last_check_date': '2026-09-04T10:00:00',
    }))
    result = meta.create_build_metadata(datetime(2026, 11, 4, tzinfo=timezone.utc))
    assert result['site_last_updated'] == '2026年11月4日'
    assert result['knowledge_base_updated_date'] == '2026年9月1日'
    assert result['data_check_date'] == '2026年9月4日'
    assert result['clinical_trials_snapshot_date'] == '2026-09-02'
    assert result['pubmed_snapshot_date'] == '2026-09-03'
    html = generate_html(result)
    for label in ['HTML生成日', '知識ベース更新日', '情報確認日', '臨床試験データ取得日', '論文データ取得日']:
        assert label in html
    assert '生成日は医学情報を再確認した日ではありません' in html


@pytest.mark.parametrize('check_type', ['monthly_web_search_failed', 'github_actions_simple', 'unknown', ''])
def test_failed_or_unverified_check_is_not_a_freshness_claim(metadata_files, check_type):
    meta.LAST_CHECK_PATH.write_text(json.dumps({'check_type': check_type, 'last_check_date': '2026-11-04'}))
    result = meta.create_build_metadata()
    assert result['data_check_date'] is None
    assert result['data_check_datetime'] is None
    assert '未記録' in generate_html(result)
    assert meta.render_metadata_placeholders('{{ data_check_date }}', result) == '未記録'


def test_missing_and_invalid_dates(metadata_files):
    meta.KNOWLEDGE_BASE_PATH.write_text('{"last_updated":"invalid"}')
    result = meta.create_build_metadata()
    assert result['knowledge_base_updated_date'] is None
    assert result['data_check_date'] is None
