# データ更新・再生成ガイド

![更新と確認の流れ](diagrams/update.svg)

この手順は、`origin/develop` の `f2cb30d` を基準に、実装を確認して2026-11-04に作成した。対象コードが変わったら、実際の入出力とともに更新する。[構成図](ARCHITECTURE.md)には各工程の責務を載せる。

```mermaid
flowchart TD
    A[公開一次情報を調べる] --> B[別作業場所に取得データを保存]
    B --> C[処理済みデータとパラメータを確認]
    A --> D[知識ベースの変更案を確認]
    C --> E[シミュレーション]
    D --> E
    E --> F[13ページを生成]
    F --> G[テスト・差分・実画面を確認]
    G --> H[担当者が公開手順を判断]
```

## 日付と作業範囲

| 確認するもの | 保存・参照箇所 | 意味 |
|---|---|---|
| 臨床試験と論文の取得日 | `data/raw/clinical_trials/YYYYMMDD.json`、`data/raw/literature/pubmed_YYYYMMDD.json` | ファイル名から読み取る取得日。内容を医療的に確認した日とは別。 |
| 情報の確認 | `data/knowledge_base/last_check.json` の内容と確認方法 | ファイルの更新だけでは一次情報の確認を意味しない。方法と出典を確認する。 |
| 知識ベースの更新 | `data/knowledge_base/clinical_programs.json` の `last_updated` と各記録の出典 | 記載内容を編集した日。個々の事実に紐づく一次情報を確認する。 |
| HTMLの生成 | `data/knowledge_base/site_metadata.json` の `build_datetime` など | サイト生成時刻。最新情報の確認日として扱わない。 |

生成日時は [`site_metadata.py`](../src/reporting/site_metadata.py) の `create_build_metadata()` が作り、取得日はrawのファイル名、情報確認日は `last_check.json` から読み込む。この基準版では `last_check.json` の種類による確認日採用の判別は行っていないため、表示日だけで内容が確認されたと判断せず、`check_type` と出典を見比べる。

作業は本体と別のworktreeで行う。以下はそのworktreeのルートで実行する例で、`$PWD` はその絶対パスを指す。ネットワーク取得は外部の公開APIにアクセスし、そのworktreeのrawと処理済みデータを書き換える。公開済みサイト、外部サービスの設定や本番データへの操作は含まれない。

## 先に状態を確認する

1. 作業対象のブランチと変更を `git status --short --branch` で確認する。他の変更がある場合は内容と所有者を把握し、上書きしない。
2. [`config/simulation_params.yaml`](../config/simulation_params.yaml)、[`clinical_programs.json`](../data/knowledge_base/clinical_programs.json)、[`last_check.json`](../data/knowledge_base/last_check.json)、[`site_metadata.json`](../data/knowledge_base/site_metadata.json) と、rawの最新ファイル名・`results/` を読む。今あるファイルを変更日だけで新鮮と判断しない。
3. 臨床試験の登録、論文、企業・規制当局の原典で、対象・日付・状態・出典URLを確認し、候補差分を整理する。`clinical_programs.json` への反映は原典の確認とレビュー後に別途行う。検索結果の断片から治療の承認や利用開始を自動確定しない。
4. この基準版の [`scripts/update_latest_info.py`](../scripts/update_latest_info.py) は `check`、`quick`、`full` の引数を分岐に使わず、どの引数でも取得・更新を含む `main()` に入る。**確認だけを目的に実行しない。** 確認だけなら上記ファイルと一次情報を読み、候補を別途記録する。

[`scripts/simple_monthly_check.py`](../scripts/simple_monthly_check.py) は検索結果を知識ベースと比較し、チェック記録を書く。検索失敗時にも日付を保存する経路があるため、検索が全て成功した証拠や医療情報の原典確認として扱わない。月次workflowは `check_output.txt` の文字列を使って結果を判定し、Issueを作成する。今回の確認ではworkflowの起動やIssueの操作を行わない。実装は [月次workflow](../.github/workflows/monthly-update-check.yml) を参照する。

## 公開データを取得する場合

実施前に取得先・書き込み先・現在の差分を確認する。現行の [`fetch_trials.py`](../src/fetch_trials.py) と [`fetch_papers.py`](../src/fetch_papers.py) は同じ日に再実行すると同名rawを上書きする。raw不変のため、**該当日のファイルがどちらか一方でも存在すれば取得を中止**する。既存のrawを削除・改名して回避しない。別途進行中のIssue #3の保存方式を取り込んで検査した後なら、同日分を上書きせず別名で保存する方法を使える。取り込み前は、次の例でどちらも存在しない日だけ取得する。

次の例は、それぞれの取得関数が `None` を返した場合に非0で中断する。既定スクリプトの終了コードだけでは失敗を見落としうるため、戻り値も検査する。臨床試験取得の後に論文取得が失敗した場合は、両方成功したと扱わず途中状態を確認する。

```bash
mac2 run -d "$PWD" -- 'set -e
  test ! -e "data/raw/clinical_trials/$(date +%Y%m%d).json"
  test ! -e "data/raw/literature/pubmed_$(date +%Y%m%d).json"
  PYTHONPATH=. uv run --no-project --python 3.11 --with-requirements requirements.txt python -c "from src.fetch_trials import fetch_clinical_trials; import sys; sys.exit(0 if fetch_clinical_trials() is not None else 1)"
  PYTHONPATH=. uv run --no-project --python 3.11 --with-requirements requirements.txt python -c "from src.fetch_papers import fetch_papers; import sys; sys.exit(0 if fetch_papers() is not None else 1)"'
```

臨床試験は `data/processed/clinical_trials.parquet`、論文は `data/processed/papers.csv` にも保存される。現行の臨床試験取得は `pageSize=1000` の1回のAPI要求であり、次ページ取得は実装されていない。論文取得も指定された検索上限を使う。取得件数と元データの範囲を確認し、網羅的と決めつけない。失敗・部分取得・取得元の制限が疑われる場合は、それを解消するまで再計算や公開判断を進めない。

## パラメータ・予測を再計算する場合

入力と知識ベースの確認が済んだ後、同じworktreeから次を順に実行する。ネットワーク取得は行わないが、既存の `data/processed/parameters.yaml`、`results/forecasts.csv`、`results/sensitivity_analysis.csv`、`results/arrival_probability.json` と `results/figs/` を更新する。

```bash
mac2 run -d "$PWD" -- 'set -e
  PYTHONPATH=. uv run --no-project --python 3.11 --with-requirements requirements.txt python src/ingest/parameters.py
  PYTHONPATH=. uv run --no-project --python 3.11 --with-requirements requirements.txt python src/sim/timeline_sim.py'
```

[`timeline_sim.py`](../src/sim/timeline_sim.py) は処理済み試験・パラメータ等から個別試験の予測と感度分析を作成し、最後に [`arrival_probability.py`](../src/sim/arrival_probability.py) を呼ぶ。後者は知識ベースと設定に基づくプログラム単位の到達確率を作る。両者は集計単位と用途が異なる。設定・実行日・入力が変わると結果は変わりうるため、差分と計算条件を併せて確認する。

## 公開ページを生成する

医療情報を自動取得せず、現在の入力と計算結果から全13ページを生成する。先頭の `build_report.py` は `site_metadata.json` と `docs/content/main/index.md`、READMEの更新日表示も更新し、`results/figs/` のPNGで公開画像を入れ替える。既存の公開画像が差し替わることを確認してから実行する。ソースと現行ページが食い違う場合もあるため、生成後は本文差分を必ず点検する。

```bash
mac2 run -d "$PWD" -- 'set -e
  PYTHONPATH=. uv run --no-project --python 3.11 --with-requirements requirements.txt python src/reporting/build_report.py
  PYTHONPATH=. uv run --no-project --python 3.11 --with-requirements requirements.txt python src/reporting/build_updates_page.py
  PYTHONPATH=. uv run --no-project --python 3.11 --with-requirements requirements.txt python src/reporting/build_action_guide_html.py
  PYTHONPATH=. uv run --no-project --python 3.11 --with-requirements requirements.txt python src/reporting/convert_md_to_html.py
  PYTHONPATH=. uv run --no-project --python 3.11 --with-requirements requirements.txt python src/reporting/build_static_pages.py'
```

| 生成工程 | 主なページ |
|---|---|
| [`build_report.py`](../src/reporting/build_report.py) | `report`、`index`、`faq`、`japan_action_guide`、`accessible_summary` |
| [`build_updates_page.py`](../src/reporting/build_updates_page.py) | `updates` |
| [`build_action_guide_html.py`](../src/reporting/build_action_guide_html.py) | `reality_and_actions` |
| [`convert_md_to_html.py`](../src/reporting/convert_md_to_html.py) | `simulation_methodology`、`regional_approval_timeline` |
| [`build_static_pages.py`](../src/reporting/build_static_pages.py) | `detailed_analysis`、`disclaimer`、`medical_info`、`patient_guide` |

各名前に `.html` を付けたものが `docs/public/` に置かれる。公開HTMLを直接編集せず、各ビルダーと `docs/content/`・`docs/development/technical/` の生成元を直す。

## 検査と受け渡し

1. `git diff --check` と `git status --short` を実行し、rawの上書きや意図しない本文・画像・日時の変更がないか確認する。`git diff` では知識ベースの出典・対象・状態と予測条件も点検する。
2. テストを2台目で実行する。`tests/test_public_contrast.py` は `check-contrast` が見つからないとスキップするため、検査前に共通ツールからworktree内の `tmp/qa-bin/` へ検査用の写しを用意し、2台目側のPATHに入れる。以下の `command -v` が失敗した場合は、そのまま成功扱いにしない。

```bash
uv run --no-project --python 3.11 python scripts/prepare_contrast_tool.py &&
mac2 run -d "$PWD" -- 'set -e
  export PATH="$PWD/tmp/qa-bin:$PATH"
  command -v check-contrast
  PYTHONPATH=. uv run --no-project --python 3.11 --with pytest --with pytest-timeout --with-requirements requirements.txt python -m pytest tests/ --timeout=60 -q'
```

この準備スクリプトは共通ツールを変更せず、専用の一時プロファイルと `--use-mock-keychain` を使う起動設定を写しに加える。Macのキーチェーンで対話を要求しないための検査設定で、配色の判定・明暗の対象・時間制限は変えない。元ツールの起動形式が変わっていれば書込み前に停止する。設定の根拠は [Google Chromeのツール向けフラグ資料](https://github.com/GoogleChrome/chrome-launcher/blob/main/docs/chrome-flags-for-tools.md)。

3. 変更したページを明暗両方の `check-contrast` で確認し、通常文字4.5:1・大きな文字3:1を下回る項目を直す。ブラウザでの確認は、配信サーバーを `127.0.0.1` に限定し、サーバーと検証を同じ `mac2 run` 内で実行する。自分が開いたページ・ブラウザとサーバーを終了する。各ページで文章、画像、リンク、日付、予測とその条件を実画面で確認する。
4. 対象の13ページが揃っていることと、生成元・公開HTML・確認日が一致することを確かめる。テストの失敗、スキップ、取得失敗、未確認の原典が残れば、範囲と理由を報告する。
5. 検査結果、変更の根拠、worktreeとブランチを報告する。コミット・push・PR・Issue操作・公開は、それぞれの明示指示と権限の範囲で行う。

## 未取込みの改善

Issue #3、#8、#9、#101 の作業はこの基準版には含まれていない。差分更新、テンプレート分離、月次検索の修正を実装済みの既定手順とは扱わない。各ブランチを取り込んだ後、実コードを再確認してこの手順と関連図を更新する。
