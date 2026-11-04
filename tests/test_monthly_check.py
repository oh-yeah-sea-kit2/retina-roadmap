"""月次チェックの依存互換性と検索失敗時の成功記録保護。"""

from unittest.mock import Mock

import primp
import pytest
from duckduckgo_search import DDGS

from scripts import simple_monthly_check as check


@pytest.mark.parametrize("profile", DDGS._impersonates)
def test_all_random_browser_profiles_are_supported(profile):
    # 通信せず、本番と同じクライアントを実際に初期化する。
    primp.Client(impersonate=profile)


@pytest.mark.parametrize("failure", ["init", "query", "empty", "partial"])
def test_failed_search_does_not_replace_success_record(monkeypatch, capsys, failure):
    monkeypatch.setattr(check, "load_knowledge_base", lambda: {"programs": {"P": {}}})
    monkeypatch.setattr(check, "load_monitor_targets", lambda: {
        "programs": {"P": {"name": "P", "company": "C"}},
        "general_queries": [{"query": "q", "label": "一般検索"}],
    })
    monkeypatch.setattr(check.time, "sleep", lambda _: None)
    client = Mock()
    client.__enter__ = Mock(return_value=client)
    client.__exit__ = Mock(return_value=False)
    if failure == "query":
        client.text.side_effect = RuntimeError("search failed")
    elif failure == "empty":
        client.text.return_value = []
    elif failure == "partial":
        client.text.side_effect = [[{"title": "data", "body": "ok"}], [], []]
    factory = Mock(return_value=client)
    if failure == "init":
        factory.side_effect = ValueError('Invalid impersonate: "edge_127"')
    monkeypatch.setattr("duckduckgo_search.DDGS", factory)
    save = Mock()
    monkeypatch.setattr(check, "save_check_results", save)
    assert check.main() == 1
    save.assert_not_called()
    output = capsys.readouterr().out
    assert "更新チェック未完了" in output
    assert "📊 更新チェック結果サマリー" not in output


def test_successful_search_retains_existing_reporting(monkeypatch, capsys):
    monkeypatch.setattr(check, "load_knowledge_base", lambda: {"programs": {"P": {}}})
    monkeypatch.setattr(check, "load_monitor_targets", lambda: {
        "programs": {"P": {"name": "P", "company": "C"}}, "general_queries": [],
    })
    monkeypatch.setattr(check, "search_program_updates", lambda *args: "No new event")
    save = Mock()
    monkeypatch.setattr(check, "save_check_results", save)
    assert check.main() is None
    save.assert_called_once()
    assert "📊 更新チェック結果サマリー" in capsys.readouterr().out
