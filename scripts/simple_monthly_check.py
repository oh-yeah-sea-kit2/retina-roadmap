#!/usr/bin/env python3
"""
GitHub Actions用の月次更新チェックスクリプト
DuckDuckGoを使用してWeb検索を行い、知識ベースとの差分を検出する
"""

import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, ".")

from scripts.utils.data_comparison import (
    load_knowledge_base,
    extract_program_info_from_text,
    compare_clinical_programs,
    format_comparison_report,
    calculate_importance_score,
    save_check_results,
)


MONITOR_TARGETS_PATH = Path("config/monitor_targets.yaml")


def load_monitor_targets(path: Path = MONITOR_TARGETS_PATH) -> dict[str, Any]:
    """月次監視対象を設定ファイルから読み込む"""
    import yaml

    if not path.exists():
        raise FileNotFoundError(f"監視対象設定が見つかりません: {path}")

    config = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(config.get("programs"), dict):
        raise ValueError("monitor_targets.yaml に programs がありません")
    if not isinstance(config.get("general_queries"), list):
        raise ValueError("monitor_targets.yaml に general_queries がありません")
    return config


def search_queries(queries: list[str]) -> str:
    """クライアントの初期化失敗も含めて検索失敗を呼出元へ伝える。"""
    from duckduckgo_search import DDGS

    results_text = []
    # 初期化も例外処理の対象。失敗を「更新なし」として扱わない。
    with DDGS(timeout=15) as ddgs:
        for query in queries:
            results = list(ddgs.text(query, max_results=5))
            results_text.extend(
                f"{r.get('title', '')} - {r.get('body', '')}" for r in results
            )
            time.sleep(1)
    return "\n".join(results_text)


def search_program_updates(program_id: str, program_name: str, company: str) -> str:
    """DuckDuckGoで治療プログラムの最新情報を検索。"""
    year = datetime.now().year
    return search_queries([
        f"{program_id} {company} retinitis pigmentosa {year} latest update",
        f"{program_name} {company} FDA approval clinical trial {year}",
    ])


def main():
    """月次更新チェック（Web検索付き）"""

    print("=" * 60)
    print("🔍 月次更新チェック（Web検索付き）")
    print(f"実行日時: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print("=" * 60)

    # 知識ベースの読み込み
    kb = load_knowledge_base()
    programs = kb.get("programs", {})

    if not programs:
        print("エラー: 知識ベースにプログラムが見つかりません")
        return 1

    print(f"\n登録プログラム数: {len(programs)}件")

    monitor_targets = load_monitor_targets()
    key_programs = monitor_targets["programs"]
    general_queries = [
        (item["query"], item["label"])
        for item in monitor_targets["general_queries"]
    ]

    all_search_text = []
    sources_queried = []
    failed_searches = []

    # 各プログラムの検索
    print("\n--- Web検索実行中 ---\n")
    for prog_id, info in key_programs.items():
        if prog_id in programs:
            print(f"🔎 {prog_id} ({info['company']}) を検索中...")
            try:
                text = search_program_updates(prog_id, info["name"], info["company"])
            except Exception as exc:
                print(f"  ⚠️ 検索失敗 ({prog_id}): {type(exc).__name__}: {exc}")
                text = ""
            if not text:
                failed_searches.append(prog_id)
            if text:
                all_search_text.append(text)
                sources_queried.append(f"DuckDuckGo: {prog_id}")
                print(f"  ✅ {len(text)}文字の情報を取得")
            else:
                print(f"  ⚠️ 情報取得失敗")

    # 一般検索
    for query, label in general_queries:
        print(f"🔎 {label} を検索中...")
        try:
            text = search_queries([query])
            if text:
                all_search_text.append(text)
                sources_queried.append(f"DuckDuckGo: {label}")
                print(f"  ✅ {len(text)}文字の情報を取得")
            else:
                failed_searches.append(label)
        except Exception as e:
            print(f"  ⚠️ 検索エラー: {e}")
            failed_searches.append(label)

    # 検索結果の分析
    print("\n--- 検索結果の分析 ---\n")
    combined_text = "\n".join(all_search_text)

    if failed_searches or not combined_text:
        print(f"⚠️ 更新チェック未完了（取得失敗: {len(failed_searches)}件）")
        print("手動で /update_rp_info check を実行してください")
        # 前回の成功記録を保持。全件取得できるまで「更新なし」と判定しない。
        return 1

    # data_comparison.pyのユーティリティで分析
    extracted = extract_program_info_from_text(combined_text)
    comparison = compare_clinical_programs(extracted, kb)

    # 検索結果から追加の新規キーワードを検出
    new_findings = _detect_new_keywords(combined_text, programs)
    if new_findings:
        for finding in new_findings:
            if finding not in comparison["important_updates"]:
                comparison["important_updates"].append(finding)

    # レポート出力
    report = format_comparison_report(comparison)
    print(report)

    # 重要な更新の有無を判定
    has_important = any(
        calculate_importance_score(u) >= 70
        for u in comparison.get("important_updates", [])
    )

    # 推奨アクション
    print("\n### 🎯 推奨アクション\n")
    if has_important:
        print("重要な更新が見つかりました！")
        print("```bash")
        print("python scripts/update_latest_info.py full")
        print("```")
    elif comparison.get("important_updates"):
        print("軽微な更新が見つかりました。")
        print("```bash")
        print("python scripts/update_latest_info.py quick")
        print("```")
    else:
        print("重要な更新はありませんでした。")

    # 検索結果の詳細を表示
    print("\n### 🔍 検索結果の詳細\n")
    print(f"- 検索クエリ数: {len(sources_queried)}")
    print(f"- 取得テキスト量: {len(combined_text)}文字")
    print(f"- 検出プログラム: {', '.join(extracted.get('programs_mentioned', []))}")

    # 結果を保存
    save_check_results(comparison, sources_queried)
    print(f"\n✅ チェック結果を保存しました")


def _detect_new_keywords(text: str, existing_programs: dict) -> list:
    """検索結果から新しいキーワードやイベントを検出

    キーワードとプログラム名が同じ文（ピリオドまたは改行で区切られた単位）内に
    出現する場合のみ検出する。
    """
    import re
    findings = []

    # テキストを文単位に分割
    sentences = re.split(r'[.\n]', text.lower())

    # 重要なイベントキーワード（高確度のもののみ）
    event_keywords = {
        "fda approved": "FDA承認済み",
        "bla submitted": "BLA提出",
        "bla accepted": "BLA受理",
        "phase 3 completed": "Phase 3完了",
        "primary endpoint met": "主要評価項目達成",
        "primary endpoint not met": "主要評価項目未達成",
        "complete response letter": "Complete Response Letter",
        "clinical hold": "Clinical Hold",
        "discontinued": "開発中止",
    }

    for sentence in sentences:
        for keyword, description in event_keywords.items():
            if keyword in sentence:
                for prog_id in existing_programs:
                    if prog_id.lower() in sentence:
                        finding = f"{prog_id}: {description}の可能性"
                        if finding not in findings:
                            findings.append(finding)

    return findings



if __name__ == "__main__":
    sys.exit(main())
