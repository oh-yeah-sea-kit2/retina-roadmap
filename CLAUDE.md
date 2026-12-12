# CLAUDE.md

このファイルは、このリポジトリで作業する際のClaude Code (claude.ai/code) へのガイダンスを提供します。

## 重要な指示

**常に日本語で応答すること。**

**重要: 大きな変更を加えた場合は、必ずCLAUDE.mdファイルも更新すること。特に以下の場合：**
- 新しいスクリプトやモジュールを追加した場合
- ディレクトリ構造を変更した場合
- 新しい開発コマンドを追加した場合
- アーキテクチャに変更を加えた場合
- 新しい依存関係を追加した場合

**HTML生成時の重要な要件：**
- HTTPで始まるURLは自動的にクリッカブルなリンクに変換すること
- テーブルはスマートフォンでも見やすいレスポンシブデザインにすること
- HTMLを修正する場合は、常に生成元のPythonコードを修正すること（手動でHTMLを編集しない）

## プロジェクト概要

網膜色素変性症（RP）の治療法がいつ頃利用可能になるかをモンテカルロシミュレーションで予測する医学研究予測システムです。臨床試験データベースからデータを取得し、処理して確率的予測を生成します。

## よく使う開発コマンド

```bash
# 依存関係のインストール
uv pip install -r requirements.txt

# テストの実行
pytest tests/

# 特定のテストファイルを実行
pytest tests/test_basic.py

# データ取得から分析まで一連の処理を実行
python src/fetch_trials.py          # 臨床試験データ取得
python src/fetch_papers.py          # 文献データ取得
python src/ingest/parameters.py     # パラメータ推定
python src/sim/timeline_sim.py      # シミュレーション実行
python src/reporting/build_report.py # レポート生成

# 公開全13ページ再生成（データ取得なし）
PYTHONPATH=. .venv/bin/python src/reporting/build_report.py
PYTHONPATH=. .venv/bin/python src/reporting/build_updates_page.py
PYTHONPATH=. .venv/bin/python src/reporting/build_action_guide_html.py
PYTHONPATH=. .venv/bin/python src/reporting/convert_md_to_html.py
PYTHONPATH=. .venv/bin/python src/reporting/build_static_pages.py

# NAC試験設計の検出力
PYTHONPATH=. .venv/bin/python scripts/analysis/nac_attack_power.py

# レポートのみ再生成（データ取得なし）
python src/reporting/build_report.py

# ローカルでHTMLレポートを確認
open docs/public/index.html         # ランディングページ
open docs/public/report.html        # シミュレーションレポート

# 最新情報で全体を更新（カスタムコマンド）
# Claude Codeで /update_rp_info と入力して実行
python scripts/update_latest_info.py
```

## アーキテクチャ概要

このコードベースは、関心の分離を明確にしたETLパイプラインアーキテクチャに従っています：

1. **データ収集層** (`src/fetch_*.py`)
   - ClinicalTrials.govとPubMed APIからデータを取得
   - Claude Codeの外部アクセス制限内で動作するようキャッシュを実装
   - 取得したデータはすべて`data/raw/`に不変のJSONファイルとして保存

2. **処理層** (`src/ingest/`)
   - 生データを分析可能な形式に変換
   - モンテカルロシミュレーション用のパラメータを推定
   - `data/processed/`に出力

3. **シミュレーションコア** (`src/sim/`)
   - モンテカルロシミュレーションエンジン
   - フェーズ遷移を含む医薬品開発タイムラインをモデル化
   - 不確実性の伝播を処理

   - `src/sim/arrival_probability.py`: 知識ベースの `forecast` を唯一のプログラム入力として、20,000回・seed 20261002で2026〜2045年の各年末の到達確率を計算。同じ薬の複数試験は1プログラムに集約。
   - 2026-10-02以降の成功率はBIO眼科の段階通過率（71.6% / 35.5% / 51.2%、申請→承認91.1%）。旧ClinicalTrials.govの完了率を効果確認の成功率として使わない。
   - 眼科平均（general）とRP過去（rp_history: 進行抑制の第3相11.1%）の2シナリオ。相関0.5と遺伝子治療第3相×0.9は仮定。既存薬は最終試験陽性を到達点とし、承認・日本への遅れのゲートは不要。
   - `results/forecasts.csv` はgeneral、`rp_history_cumulative_approval_probability`も保持。プログラム単位の両シナリオは`results/arrival_probability.json`。

4. **出力層** (`src/viz/` と `src/reporting/`)
   - 異なる対象者向けの可視化を生成
   - 複数の形式（技術者向け、患者向け、一般向け）で自動レポートを作成
   - `arrival_visualization.py` が到達確率のインラインSVGと同じ数値の表を生成し、トップ・レポートに組み込む。
   - `build_simulation_methodology_html.py` は `docs/development/technical/simulation_methodology.md` から公開ページを生成。
   - `build_static_pages.py` は従来の手書き4ページを `docs/content/main/{detailed_analysis,disclaimer,medical_info,patient_guide}.md` とPythonテンプレートから再生成。医療従事者ページには `for_doctor_checklist.md` を組み込む。公開HTMLは直接編集しない。
   - `scripts/analysis/nac_attack_power.py`: NAC試験設計の検出力（numpy/scipy）。NACが効く確率を推定するものではない。

## 実装上の重要な考慮事項

1. **外部APIアクセス**: Claude Codeの限定的な外部アクセスで動作するよう設計：
   - すべてのAPIレスポンスを`data/raw/`にローカルキャッシュ
   - 再ダウンロードを避けるため増分取得を使用
   - オフライン分析用に処理済みデータを保存

2. **Pythonバージョン**: SYSTEM.mdで指定されているPython 3.11を使用

3. **データの不変性**: `data/raw/`内のファイルは決して変更しない - これにより再現性を確保

4. **モンテカルロパラメータ**: 主要なシミュレーションパラメータは設定ファイルに保存し、バージョン管理する

5. **テスト戦略**: すべてのデータ処理とシミュレーションロジックには対応するテストが必要

6. **Web検索（重要）**: 最新情報を検索する際は、必ず以下の優先順位で使用すること：
   - **第1優先**: gemini-searchコマンドが利用可能な場合
     ```bash
     gemini --prompt "WebSearch: <検索クエリ>"
     ```
   - **第2優先**: gemini-searchが利用できない場合のみ、ビルトインのWebSearchツールを使用
   - **用途**: 最新の臨床試験情報、論文情報、規制承認状況の取得に使用

7. **GitHub Actions YAMLファイルの検証（必須）**: `.github/workflows/`内のYAMLファイルを作成・修正する際は、**必ず**`act`コマンドで構文チェックを行うこと：
   ```bash
   # YAMLファイル作成・修正後に必ず実行
   act --list
   ```
   - エラーが出た場合は修正してから再度チェック
   - 構文が正しければワークフロー一覧が表示される
   - `act`がインストールされていない場合は `brew install act` で導入

## プロジェクト固有のコンテキスト

- 主な対象者：研究者、RP患者、一般市民
- 再現性と透明性を重視
- 結果はGitHub Pages経由で公開
- すべての可視化でアクセシビリティを考慮（色覚異常対応のパレット）
- レポートは異なる対象者向けに複数の形式で生成

## 開発ワークフロー

**重要: すべての変更は必ずPull Request（PR）を通して適用すること**

1. **ブランチ戦略**:
   - `develop`ブランチに直接コミット・プッシュしない
   - 機能追加・修正は必ず新しいブランチを作成: `feature/xxx`, `fix/xxx`, `docs/xxx`
   - 変更完了後はPRを作成し、レビュー後に`develop`にマージ

2. **PR作成の手順**:
   ```bash
   # 1. developブランチから最新を取得
   git checkout develop && git pull

   # 2. 新しいブランチを作成
   git checkout -b fix/issue-number-description

   # 3. 変更を実装・コミット
   git add . && git commit -m "fix: description"

   # 4. リモートにプッシュ
   git push -u origin fix/issue-number-description

   # 5. PRを作成
   gh pr create --base develop --title "fix: description" --body "..."
   ```

4. すべてのデータ変換をコード化（手動ステップなし）
5. 外部依存関係やAPIキーが必要な場合は文書化
6. 変更をコミットする前にテストを実行

## 重要なファイル

- `TASK_LIST.json`: 詳細な実装ロードマップ（完了済み）
- `README.md`: 包括的なプロジェクト仕様と方法論
- `SYSTEM.md`: Claude Code操作手順
- `docs/public/index.html`: ランディングページ（build_landing_page.pyで生成）
- `docs/public/report.html`: 自動生成されるシミュレーションレポート（build_report.pyで生成）
- `docs/content/`: Markdownソースファイル
- `docs/development/`: 開発ドキュメント
- `.github/workflows/ci.yml`: GitHub Actions CI/CD設定
- `scripts/update_latest_info.py`: 最新情報自動更新スクリプト
- `.claude/commands/update_rp_info.md`: Claude Code用カスタムコマンド /update_rp_info
- `data/knowledge_base/`: 構造化された治療プログラム情報の知識ベース

## docsディレクトリ構造（2025年7月24日更新）

```
docs/
├── public/          # GitHub Pages公開用
│   ├── *.html      # 公開用HTMLファイル
│   └── images/     # 図表（CDF.png等）
├── content/         # Markdownソース
│   ├── main/       # メインコンテンツ
│   ├── medical/    # 医療従事者向け
│   └── regional/   # 地域別情報
├── development/     # 開発ドキュメント
│   ├── planning/   # 計画・提案書
│   └── technical/  # 技術仕様書
└── checklists/      # チェックリスト類
```

## 完了したタスク（2025年6月25日時点）

1. ✅ 初期ディレクトリ構造の構築
2. ✅ 臨床試験データ取得機能（ClinicalTrials.gov API v2対応）
3. ✅ PubMed文献データ取得機能
4. ✅ 治験パラメータ推定（成功率・期間）
5. ✅ モンテカルロシミュレーション（10,000回/プログラム）
6. ✅ 感度分析とトルネード図生成
7. ✅ 自動レポート生成（Markdown/HTML）
8. ✅ 開発ボトルネック分析ドキュメント
9. ✅ GitHub Actions CI/CDパイプライン

## 主な分析結果

- **最速承認予測（米国FDA）**:
  - **MCO-010（Nanoscope社）**: 2026年（BLA rolling submission進行中、Priority Review対象）
  - **OCU400（Ocugen社）**: 2027年（Phase 3 liMeliGhT、2026年H1 BLA開始予定）
  - Beacon AGTC-501: 2029年（VISTA試験登録完了、2026年H2トップラインデータ）
  - PYC VP-001: 2030年（Phase 2/3 registrational study FDA alignment完了）
- **日本承認予測**:
  - MCO-010: 2029年（先駆け指定により遅延約2年に短縮）[90%信頼区間: 2028-2029年]
  - OCU400: 2032年（FDA承認の5年後）[90%信頼区間: 2031-2033年]
  - VP-001: 2035年（FDA承認の5年後）[90%信頼区間: 2034-2036年]
- **全体中央値**: 2035年（FDA承認）
- **段階通過率（2026-10-02以降）**: Phase 1: 71.6%, Phase 2: 35.5%, Phase 3: 51.2%、申請→承認91.1%（BIO眼科）。RP進行抑制の過去シナリオはPhase 3が11.1%。
- **アクティブな試験数**: 55件（重要な完了試験含む）

## 最近の更新履歴

`docs/development/update_history.md` にある（`scripts/update_latest_info.py` がそこへ追記する）。古い回の数値は当時の値なので、現行値として使わない。
