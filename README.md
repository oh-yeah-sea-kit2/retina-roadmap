# 網膜色素変性症（RP）治療開発ロードマップ

[![Last Updated](https://img.shields.io/badge/Last%20Updated-2026--10--02-blue)](https://oh-yeah-sea-kit2.github.io/retina-roadmap/)

網膜色素変性症（Retinitis Pigmentosa, RP）の治療開発を公開情報から整理し、承認・試験到達の見通しを確率と幅で示す、本人のための道具と計画です。治療の効果・承認・利用開始を保証するものではなく、医学的助言の代わりにはなりません。

[公開サイト](https://oh-yeah-sea-kit2.github.io/retina-roadmap/docs/public/index.html) / [音声読み上げ対応版](https://oh-yeah-sea-kit2.github.io/retina-roadmap/docs/public/accessible_summary.html)

## 全体の流れ

![取得・計算・公開ページ生成の流れ](docs/diagrams/pipeline.svg)

ClinicalTrials.govとPubMedの取得結果を保存し、臨床試験・知識ベース・設定から計算結果を生成します。公開HTMLはPythonとMarkdownから生成します。知識ベースの確認、データ取得、HTML生成は別の作業であり、生成しただけで情報を再確認した扱いにはしません。

| 知りたいこと | 手順の正本 | ブラウザで読む版 |
|---|---|---|
| 各処理の責務と入出力 | [ARCHITECTURE.md](docs/ARCHITECTURE.md) | [アーキテクチャ](docs/architecture.html) |
| 更新・再生成・検査の順番 | [UPDATE_GUIDE.md](docs/UPDATE_GUIDE.md) | [更新手順](docs/update-guide.html) |
| このREADME | README.md | [開発者向け入口](docs/overview.html) |

この手順は `origin/develop` の `f2cb30d` を基準に、実コードと照合しています。計画書にある機能を、実装済みとして扱いません。

## 最初に確認する

リポジトリの本体を編集せず、作業用worktreeで進めます。既定ブランチは `develop` です。

```bash
git -C /Users/kyohei/workspace/retina-roadmap status --short
git -C /Users/kyohei/workspace/retina-roadmap worktree list
```

Pythonは3.11、依存関係は [requirements.txt](requirements.txt) を使います。以下のPythonコマンドはプロジェクトのルートから実行します。`pip`による個別環境は作らず、`uv run`で依存関係をそろえます。

## 既存データから再生成する

データを取り直さず、全13公開ページを生成する経路です。手元から次の形で2台目へ送ります。`<絶対worktree>` は作業する写しの絶対パスに置き換えます。

```bash
mac2 run -d <絶対worktree> -- '
  PYTHONPATH=. uv run --no-project --python 3.11 --with-requirements requirements.txt python -m src.reporting.build_report &&
  PYTHONPATH=. uv run --no-project --python 3.11 --with-requirements requirements.txt python -m src.reporting.build_updates_page &&
  PYTHONPATH=. uv run --no-project --python 3.11 --with-requirements requirements.txt python -m src.reporting.build_action_guide_html &&
  PYTHONPATH=. uv run --no-project --python 3.11 --with-requirements requirements.txt python -m src.reporting.convert_md_to_html &&
  PYTHONPATH=. uv run --no-project --python 3.11 --with-requirements requirements.txt python -m src.reporting.build_static_pages
'
```

この経路はHTML生成日、派生Markdown、READMEの日付バッジも更新します。臨床試験・知識ベースの更新日と混同しないでください。計算からやり直す場合は、先に `src.ingest.parameters`、次に `src.sim.timeline_sim` を実行します。原典を確認したうえで入力を更新する手順は [UPDATE_GUIDE.md](docs/UPDATE_GUIDE.md) にまとめています。

## 開発資料を再生成する

README・構成・更新手順のMarkdownと図は、次のコマンドで3つのHTMLへ反映します。公開13ページとは別の開発資料で、医療データの取得・再計算は行いません。

```bash
uv run --no-project --python 3.11 --with-requirements requirements.txt python scripts/build_pipeline_docs.py
```

## 検査する

```bash
uv run --no-project --python 3.11 python scripts/prepare_contrast_tool.py &&
mac2 run -d <絶対worktree> -- '
  export PATH="$PWD/tmp/qa-bin:$PATH" &&
  PYTHONPATH=. uv run --no-project --python 3.11 --with-requirements requirements.txt --with pytest --with pytest-timeout python -m pytest tests/ --timeout=60 -q
'
```

配色テストは `check-contrast` がないとスキップするため、[更新手順の検査節](docs/UPDATE_GUIDE.md#検査と受け渡し)に従って検査用PATHへ配置します。公開ページはPC幅の実画面と、`check-contrast` のライト・ダーク両方で確認します。ブラウザ検査・配信サーバーも同じ `mac2 run` の中で立て、127.0.0.1だけで待ち受けます。自分が開いたブラウザのcontextとサーバーは必ずfinallyで閉じます。

検査用GitHub CIは追加・実行しません。既存の [.github/workflows/ci.yml](.github/workflows/ci.yml) は現在の構成を読むための参照であり、検査をそこへ移す案内ではありません。コミット・push・PR・公開は別の明示指示がある場合だけ行います。

## 主なファイル

| 場所 | 内容 |
|---|---|
| data/raw/clinical_trials/ | ClinicalTrials.gov取得時のJSON。既存rawは変更しない |
| data/raw/literature/ | PubMed取得時のJSON |
| data/knowledge_base/clinical_programs.json | 出典・対象・治療方式・出来事を人が確認した知識ベース |
| data/processed/ | clinical_trials.parquet、papers.csv、parameters.yaml |
| config/simulation_params.yaml | 計算の前提・成功率・シナリオ |
| config/monitor_targets.yaml | 月次検索の監視対象とクエリ |
| src/ingest/parameters.py | 試験データと設定からパラメータを生成 |
| src/sim/timeline_sim.py | 試験別の条件付き承認時期・感度分析・図の生成 |
| src/sim/arrival_probability.py | 知識ベースから失敗を含む到達確率を計算 |
| src/reporting/ | 公開ページの生成元と共通の表示処理 |
| docs/content/ | 患者ガイド、地域別情報などのMarkdown生成元 |
| docs/public/ | 公開HTML・CSS・JavaScript・画像 |
| results/ | 予測CSV、到達確率JSON、図 |
| scripts/workflow_improvements.py | ダミー取得を含む試作。実運用の更新には使わない |

## 未取込みの改善との関係

![元データ・派生データ・生成物を分ける](docs/diagrams/artifacts.svg)

以下は別Issueの作業であり、この文書の基準コミットにはまだ含まれません。取込み後は、該当ブランチの手順と実ファイルを確認してこの正本を更新します。

| Issue | 対象 | 取込み後に確認する入口 |
|---|---|---|
| [#101 月次検索エラー](https://github.com/oh-yeah-sea-kit2/retina-roadmap/issues/101) | 検索依存の互換性・失敗判定 | requirements.txt、scripts/simple_monthly_check.py |
| [#3 定期更新](https://github.com/oh-yeah-sea-kit2/retina-roadmap/issues/3) | 確認と反映の分離・全ページ取得・候補通知 | scripts/update_latest_info.py、src/updates/trial_check.py |
| [#8 差分更新](https://github.com/oh-yeah-sea-kit2/retina-roadmap/issues/8) | SHA256比較と必要な工程だけの再生成 | scripts/smart_update.py、src/updates/manager.py |
| [#9 テンプレート分離](https://github.com/oh-yeah-sea-kit2/retina-roadmap/issues/9) | レポート文章とHTML枠の分離 | templates/、docs/TEMPLATE_GUIDE.md |
| [#6 統一データモデル](https://github.com/oh-yeah-sea-kit2/retina-roadmap/issues/6) | 複数ソースの統合方針と移行 | 計画。実装済みの運用経路とは区別する |

旧READMEの設計案・過去の数値はgit履歴に残しています。最新の見通しは公開レポートと、その入力・出典を確認してください。生成元を通さずに公開HTMLやrawを直さないでください。
