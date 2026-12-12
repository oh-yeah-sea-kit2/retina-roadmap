# データ処理の構成

この文書は `origin/develop` の `f2cb30d` 時点の実装を説明する。網膜色素変性症の治療開発情報を集計し、仮定に基づく予測と参照元を公開する。予測は承認や個人の治療結果を保証しない。各モジュールの正本は下表のリンク先であり、実行方法と確認項目は [更新手順](UPDATE_GUIDE.md) を参照する。

## 現在のデータフロー

![現行データフロー](diagrams/pipeline.svg)

```mermaid
flowchart TD
    CT[ClinicalTrials.gov API] --> FT[fetch_trials.py]
    PM[PubMed E-utilities] --> FP[fetch_papers.py]
    FT --> RCT[data/raw/clinical_trials/*.json]
    FT --> TR[data/processed/clinical_trials.parquet]
    FP --> RPM[data/raw/literature/pubmed_*.json]
    FP --> PAP[data/processed/papers.csv]
    CFG[config/simulation_params.yaml] --> PAR[parameters.py]
    TR --> PAR
    PAR --> PY[data/processed/parameters.yaml]
    TR --> SIM[timeline_sim.py: 試験単位]
    PY --> SIM
    CFG --> SIM
    KB[data/knowledge_base/clinical_programs.json] --> SIM
    SIM --> FORE[results/forecasts.csv]
    SIM --> SENS[results/sensitivity_analysis.csv]
    SIM --> FIG[results/figs/*.png]
    SIM --> ARR[arrival_probability.py: プログラム単位]
    KB --> ARR
    CFG --> ARR
    ARR --> AP[results/arrival_probability.json]
    FORE --> REPORT[build_report.py]
    SENS --> REPORT
    FIG --> REPORT
    TR --> REPORT
    PAP --> REPORT
    PY --> REPORT
    KB --> REPORT
    AP --> REPORT
    REPORT --> PUBLIC[docs/public/*.html / images]
    MD[docs/content と技術Markdown] --> BUILD[個別ページビルダー]
    KB --> BUILD
    BUILD --> PUBLIC
```

`timeline_sim.py` は最後に `arrival_probability.run()` を呼ぶ。ただし到達確率の計算は試験Parquetや `forecasts.csv` を入力にせず、知識ベースと設定を別に読む。[試験単位の処理](../src/sim/timeline_sim.py#L935)と[到達確率の処理](../src/sim/arrival_probability.py#L173)を参照する。

## 責務と入出力

| 工程 | 実装 | 読み込むもの | 作成・更新するもの |
|---|---|---|---|
| 試験取得 | [fetch_trials.py](../src/fetch_trials.py) | ClinicalTrials.gov v2の網膜色素変性症・介入試験検索 | `data/raw/clinical_trials/YYYYMMDD.json`、Phase 1〜3を含む試験を整形した `data/processed/clinical_trials.parquet` |
| 論文取得 | [fetch_papers.py](../src/fetch_papers.py) | PubMed検索結果と詳細XML | `data/raw/literature/pubmed_YYYYMMDD.json`、`data/processed/papers.csv` |
| パラメータ | [parameters.py](../src/ingest/parameters.py) | 試験Parquet、`config/simulation_params.yaml` | フェーズ期間・成功率・規制期間などを収めた `data/processed/parameters.yaml` |
| 試験単位の予測 | [timeline_sim.py](../src/sim/timeline_sim.py) | 試験Parquet、パラメータ、設定、治療プログラムの知識ベース | `results/forecasts.csv`、`results/sensitivity_analysis.csv`、`results/figs/` 内の3図。最後に到達確率も実行 |
| プログラム単位の到達確率 | [arrival_probability.py](../src/sim/arrival_probability.py) | 知識ベース、シミュレーション設定 | `results/arrival_probability.json`。対象は `forecast` が設定されたプログラム |
| レポートと4ページ | [build_report.py](../src/reporting/build_report.py) | 加工済み試験・論文・パラメータ、予測結果、知識ベース、生成メタデータ | `docs/content/main/index.md`、`report.html`、`index.html`、`faq.html`、`japan_action_guide.html`、`accessible_summary.html`。図を `docs/public/images/` へコピーし、日時・READMEバッジも更新 |
| 更新履歴 | [build_updates_page.py](../src/reporting/build_updates_page.py) | 知識ベース、`last_check.json`、`update_history.json`、サイトメタデータ | `docs/public/updates.html` |
| 行動ガイド | [build_action_guide_html.py](../src/reporting/build_action_guide_html.py) | `docs/content/main/reality_and_actions.md` | `docs/public/reality_and_actions.html` |
| 方法論・地域別 | [convert_md_to_html.py](../src/reporting/convert_md_to_html.py) | 技術資料の `simulation_methodology.md` と地域別Markdown | `simulation_methodology.html`、`regional_approval_timeline.html` |
| その他の4ページ | [build_static_pages.py](../src/reporting/build_static_pages.py) | `docs/content/main/` の各Markdown、医療従事者向けチェックリスト | `detailed_analysis.html`、`disclaimer.html`、`medical_info.html`、`patient_guide.html` |

公開HTMLは上記の生成結果である。文章やレイアウトは対応するMarkdown・Python生成元で変更し、公開HTMLを直接編集しない。`docs/content/main/index.md` は入力の手書き文書ではなく `build_report.py` の生成出力である。[ページ生成の本体](../src/reporting/build_report.py#L511)、[静的ページ生成](../src/reporting/build_static_pages.py#L544)、[図コピー](../src/reporting/build_report.py#L553)を参照する。

## 主なデータ形式

| ファイル | 形式と主なフィールド | 後続の使い方 |
|---|---|---|
| `data/raw/clinical_trials/*.json` | API応答JSON。`studies[].protocolSection` 内に試験識別子、状態、フェーズ、スポンサー | 取得時の記録。加工済み試験の由来を確認する |
| `data/processed/clinical_trials.parquet` | `NCTId`、`BriefTitle`、`Phase`、`StartDate`、`CompletionDate`、`Status`、`SponsorName` | パラメータ推定、試験単位の予測、レポート集計 |
| `data/processed/papers.csv` | `PMID`、`Year`、`Title`、`Journal` | レポートの論文数・年別集計 |
| `data/knowledge_base/clinical_programs.json` | `last_updated` と `programs`。プログラムごとに `trial_ids`、企業、段階、対象、`message_design`、`forecast` 等 | 試験IDとプログラムの対応、患者向け分類、到達確率の入力 |
| `data/processed/parameters.yaml` | `metadata`、`phase_durations_years`、`phase_success_rates`、`success_rate_policy`、`regulatory_timelines_years`、`simulation_parameters` 等 | 試験単位シミュレーションの仮定と乱数設定 |
| `results/forecasts.csv` | `NCTId`、`Phase`、段階平均の過去成功率、残段階の累積到達確率、米国・日本の中央値と10〜90%点 等 | 試験行ごとの予測表。年の分位点は到達した試行に条件付く |
| `results/arrival_probability.json` | `as_of`、`seed`、`simulations`、`years`、`groups`、`programs` 等 | 進行抑制・視覚再建グループ別の「少なくとも1つ」の到達確率表示 |
| `data/knowledge_base/site_metadata.json` | `build_datetime`、`data_check_datetime`、`clinical_trials_snapshot_date`、`pubmed_snapshot_date` 等 | HTML生成日時と既存チェック・取得日の表示。生成日時を情報の再確認日と同一視しない |

[試験の整形](../src/fetch_trials.py#L52)、[論文の整形](../src/fetch_papers.py#L130)、[予測値の集約](../src/sim/timeline_sim.py#L561)、[日時の生成](../src/reporting/site_metadata.py#L37)が各形式の根拠となる。

## 2つの予測と対応付け

`timeline_sim.py` は試験の行を起点とし、各行について到達年、段階の過去成功率、残段階の累積到達確率、感度分析を出力する。`arrival_probability.py` は知識ベースのプログラムを起点とし、複数試験が同一プログラムに属してもプログラムを1回として扱い、グループに少なくとも1つ届く確率を出す。計算対象・単位が違うため、2つの結果を試験件数の違いだけで比較しない。

試験行と知識ベースは、まず `trial_ids` で対応付け、一致がない場合は試験名・スポンサーに対するプログラム名等の文字列一致を使う。これは表示・計算上の対応付けであり、ClinicalProgramという統一モデルに複数ソースが自動統合される仕組みではない。[対応付けの実装](../src/reporting/message_design.py#L42)と[到達確率の単位](../src/sim/arrival_probability.py#L1)を参照する。

## 更新確認・エラー・再現性

- [月次ワークフロー](../.github/workflows/monthly-update-check.yml)は月次と手動起動でWeb検索チェックを行い、結果をGitHub Issueに記録する。公開ページの再生成・公開とは別の工程である。[検索本体](../scripts/simple_monthly_check.py)が更新の候補を出し、確認済みの医療情報に自動で変えるものではない。
- 試験・論文の取得関数は通信エラー等を表示して `None` を返す実装である。CLIの終了コードだけに頼らず、取得結果と生成されたデータを確認し、失敗したら後続の再生成を進めない。[試験取得の例外処理](../src/fetch_trials.py#L114)、[論文取得の失敗処理](../src/fetch_papers.py#L140)。
- 現行の試験取得は1ページ最大1,000件、論文検索は最大2,000件を要求し、続きのページを取得する処理はない。全件を取得したと決めず、取得件数と提供元の検索結果を照合し、上限に達する場合は分割取得やページ対応を検討する。[試験検索](../src/fetch_trials.py#L17)、[論文検索](../src/fetch_papers.py#L130)。
- `data/raw/` の既存スナップショットは不変として扱う。一方、現行の取得スクリプトは日付だけを使った名前で書き込むため、同日の再取得は同名ファイルを上書きする。運用では既存の同日ファイルを保護した隔離作業場所で取得し、差分を確認してから扱う。[試験の書き込み](../src/fetch_trials.py#L37)、[論文の書き込み](../src/fetch_papers.py#L160)。
- 試験単位は `parameters.yaml` の乱数seed、プログラム単位は `simulation_params.yaml` のseedを用いる。しかし両者は実行日も基準にするため、入力とseedが同じでも実行日が違えば同一結果とは限らない。再検証時は入力、設定、seed、基準日、実行環境を記録する。[試験単位](../src/sim/timeline_sim.py#L565)、[プログラム単位](../src/sim/arrival_probability.py#L87)。
- [site_metadata.py](../src/reporting/site_metadata.py#L58)はHTML生成日時と取得日を別項目で持つが、現行版の `data_check_datetime` は `last_check.json` の日付を読み、チェック方式による成否の判定は行わない。`check_type` と元のチェックログを併せて確かめ、生成日や失敗したチェック日を情報確認の成功と扱わない。
- [workflow_improvements.py](../scripts/workflow_improvements.py#L144)の `DataManager` は空の試験・論文を返す試作品であり、実データの取得や更新の本経路ではない。`DataIntegrator`、`ClinicalProgram` 統一モデル、Jinjaテンプレート、ファイルのSHA256によるスマート更新は、この版の上図には組み込まれていない。追加や切替を扱うときは、その変更を取り込んだ版の実コードと検査結果を確認する。
