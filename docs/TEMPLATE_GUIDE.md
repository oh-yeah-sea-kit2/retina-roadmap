# レポートのテンプレート編集

## 生成の流れ

<svg xmlns="http://www.w3.org/2000/svg" role="img" aria-label="データをPythonで整形し、Markdown部品、HTML枠の順に描画する" viewBox="0 0 760 210"><g fill="#e8f4f8" stroke="#236b8e" stroke-width="2"><rect x="20" y="20" width="340" height="65" rx="8"/><rect x="400" y="20" width="340" height="65" rx="8"/><rect x="20" y="125" width="340" height="65" rx="8"/><rect x="400" y="125" width="340" height="65" rx="8"/></g><g fill="#203346" font-family="sans-serif" font-size="18" text-anchor="middle"><text x="190" y="59">データ → Pythonで集計・表示整形</text><text x="570" y="59">report/*.md.j2 → Markdown</text><text x="190" y="164">HTMLユーティリティで本文を変換</text><text x="570" y="164">base・partials → report.html</text></g><path d="M365 52H390m-8-7 8 7-8 7M570 90v15H190v15m-7-8 7 8 7-8M365 157h25m-8-7 8 7-8 7" fill="none" stroke="#236b8e" stroke-width="2"/></svg>

文章の正本は `templates/report/*.md.j2`。集計・選定・数値書式は `src/reporting/build_report.py` に残す。テンプレート移行では医療情報と計算方法を変更しない。

| 編集するもの | 生成元 |
|---|---|
| レポートの文章・表の行 | templates/report/*.md.j2 |
| HTMLの枠とCSS | templates/base.html |
| ナビゲーション・フッター | templates/partials/report_*.html |
| 本文の挿入位置 | templates/pages/report.html |
| テンプレート環境・フィルター | src/reporting/template_engine.py |

## 描画と確認

リポジトリのルートで `PYTHONPATH=. uv run --no-project --python 3.11 --with-requirements requirements.txt python src/reporting/build_report.py` を実行する。これはデータを取得せず、レポートと関連ページ・生成日時を更新する。

`ReportGenerator().generate_report('pages/report.html', context)` で描画する。`context` のキーは直接参照でき、`data` から辞書全体も参照できる。`generated_at` は描画時のUTC日時で、データ確認日とは区別する。必須値の不足は `StrictUndefined` で失敗させる。

テンプレートの位置はモジュールからの絶対パスで決まる。ただし既存のデータ読込処理はルートからの実行を前提とする。

## HTMLの扱い

<svg xmlns="http://www.w3.org/2000/svg" role="img" aria-label="通常データはHTMLエスケープ、管理されたMarkdownだけ本文変換を行う" viewBox="0 0 760 150"><g fill="#e8f4f8" stroke="#236b8e" stroke-width="2"><rect x="15" y="15" width="730" height="50" rx="8"/><rect x="15" y="85" width="730" height="50" rx="8"/></g><g fill="#203346" font-family="sans-serif" font-size="18" text-anchor="middle"><text x="380" y="47">通常データ → HTMLエスケープ → 文字として表示</text><text x="380" y="117">管理されたMarkdown → 本文変換 → HTMLへ挿入</text></g></svg>

HTMLは自動エスケープする。Markdown部品（`.md.j2`）は既存互換のためエスケープしない。`markdown` フィルターと `Markup` はリポジトリ管理下の本文・CSSだけに使う。HTMLを無害化する機能ではない。外から取得したHTMLやテンプレートは直接渡さない。

`autolink` フィルターは平文をエスケープしてからHTTP/HTTPSのURLをリンクにする。生成済みHTMLには使わない。テンプレートを使うために `safe` を追加する前に、その文字列の生成元を確認する。

## 依存ライブラリの確認

[Jinja公式API](https://jinja.palletsprojects.com/en/stable/api/)に従い、FileSystemLoader・自動エスケープ・StrictUndefinedを指定した。Jinja2は3.1.6を固定し、検証はPython 3.11で実施する。

2026-11-04に最近のIssue 50件とPR 30件を確認した。[#2162 safeの意味](https://github.com/pallets/jinja/issues/2162)では作者がエスケープとは別の指定だと説明している。[#2180 Python 3.14のキャッシュ問題](https://github.com/pallets/jinja/issues/2180)は未解決の報告で、ここでは3.11を使う。[#2109 閉じていない文字列の処理時間](https://github.com/pallets/jinja/issues/2109)も報告があるため、外部作成テンプレートを読ませない。

## 検査

`tests/test_template_engine.py` はエスケープ、未定義値、フィルター、作業場所に依存しない読込、実データからの描画を確認する。移行時は同一入力に対する旧・新のMarkdownとHTMLのバイト一致も確認した。画面を変えるときはPC幅で実画面と明暗両方の配色を確認する。

このHTML版は `PYTHONPATH=. uv run --no-project --python 3.11 --with-requirements requirements.txt python -m src.reporting.template_engine --guide` で再生成する。
