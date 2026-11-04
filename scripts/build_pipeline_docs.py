#!/usr/bin/env python3
"""Build illustrated developer docs from repository-authored Markdown only.

The command is independent of the current directory and does not fetch data or
regenerate patient pages. Markdown and this script are the sources of truth.
"""
from html import escape
import os
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit, urlunsplit

from bs4 import BeautifulSoup
import markdown
from markdown.extensions.toc import slugify_unicode

ROOT = Path(__file__).resolve().parents[1]
PAGES = {
    ROOT / 'README.md': ROOT / 'docs/overview.html',
    ROOT / 'docs/ARCHITECTURE.md': ROOT / 'docs/architecture.html',
    ROOT / 'docs/UPDATE_GUIDE.md': ROOT / 'docs/update-guide.html',
}
DIAGRAMS = {
    'pipeline': ('現行の取得・計算・表示の流れ', [
        ('ClinicalTrials.gov / PubMed → fetch_trials / fetch_papers', '取得時の応答を data/raw/ に保存、Parquet・CSVへ整形'),
        ('clinical_trials.parquet + simulation_params.yaml → parameters.yaml', 'papers.csvはレポートの資料。パラメータ推定には使わない'),
        ('試験 + parameters + 知識ベース → timeline_sim / arrival_probability', '条件付きの承認時期と、失敗を含む到達確率を区別する'),
        ('results/ + 知識ベース + Markdown → reporting の5ビルダー', '全13公開HTML、派生Markdown、図のコピー、生成日を更新'),
    ]),
    'artifacts': ('元データと生成物の扱い', [
        ('取得記録：data/raw/', 'その時点の応答。既存ファイルを手で直さない'),
        ('確認した知識：data/knowledge_base/clinical_programs.json', '出典・確認日・出来事をレビューして更新する'),
        ('派生データ：data/processed/ と results/', '入力と計算条件を確認してから再生成する'),
        ('公開ページ：docs/public/', 'Python・Markdown・CSSが生成元。HTMLを手修正しない'),
    ]),
    'update': ('更新と確認の順番', [
        ('1. 差分・出典・作業範囲を確認', '取得する作業と、既存データで再生成する作業を分ける'),
        ('2. 必要な入力だけ取得・レビュー', '知識ベースへの医学的な解釈の反映は別に確認する'),
        ('3. パラメータ → シミュレーション → 公開ページ生成', '再生成だけなら取得・計算を省き、既存5ビルダーを実行'),
        ('4. 差分・テスト・実画面・明暗配色を確認', '確認日と生成日を区別し、公開・GitHub操作は別の指示で行う'),
    ]),
    'page-builders': ('公開13ページを作る5つのビルダー', [
        ('1. build_report', 'report / index / faq / japan_action_guide / accessible_summary'),
        ('2. build_updates_page', 'updates：知識ベースと確認記録から更新状況を表示'),
        ('3. build_action_guide_html', 'reality_and_actions：行動ガイドのMarkdownを変換'),
        ('4. convert_md_to_html', 'simulation_methodology / regional_approval_timeline'),
        ('5. build_static_pages', 'detailed_analysis / disclaimer / medical_info / patient_guide'),
    ]),
    'dates': ('別々に扱う4つの日付', [
        ('API取得日：data/raw のファイル名', '公開APIの応答を取得した日。医学的に確認した日とは別'),
        ('情報確認日：last_check の内容・方式・出典', '検索・確認に成功したかを記録で確かめる'),
        ('知識ベース更新日：clinical_programs の last_updated', '内容を編集した日。各事実の出典と合わせて読む'),
        ('HTML生成日：site_metadata の build_datetime', '既存入力からページを作った日時。情報の再確認とは別'),
    ]),
    'scope': ('作業を始める前の状態確認', [
        ('ブランチとworktreeを確認', '本体・他の作業者の変更を上書きしない'),
        ('入力・設定・出典の差分を確認', 'ファイルのmtimeだけで、情報の新しさを判断しない'),
        ('実装されているコマンドと書込先を確認', '基準版の update_latest_info は引数で確認専用にならない'),
    ]),
    'schema': ('データの形式と対応関係', [
        ('試験：NCTId / Phase / Status / SponsorName', 'API応答のJSONを試験単位のParquetに整形する'),
        ('知識ベース：programs / trial_ids / forecast / 出典', '試験IDを優先して対応付け、未一致の場合は文字列で補う'),
        ('予測：forecasts.csv / sensitivity_analysis.csv', '試験ごとの段階成功率・累積到達確率・到達年の分位点'),
        ('到達確率：arrival_probability.json', 'プログラム単位とグループ単位の確率。試験行と単位が違う'),
    ]),
    'predictions': ('2つの計算経路を区別する', [
        ('timeline_sim：試験Parquet + パラメータ + 設定 + 知識ベース', '試験ごとに条件付き承認年・累積到達確率を計算する'),
        ('試験の行 → forecasts.csv / sensitivity_analysis.csv / 図', '到達した試行の年の幅と、到達しない可能性を別に読む'),
        ('arrival_probability：知識ベースの forecast + 設定', 'forecasts.csvを入力にせず、プログラムを1回ずつ数える'),
        ('プログラム → グループの「少なくとも1つ」の到達確率', '同じ薬の複数試験を、別々の薬として重複計上しない'),
    ]),
    'reliability': ('失敗を成功と扱わないための確認', [
        ('取得：戻り値・件数・提供元の検索範囲を確認', '基準版は1ページ取得。同日rawの上書きを事前に止める'),
        ('情報：確認方法・一次出典・確認した日付を記録', 'HTML生成日や、失敗した検索の日付を確認日に使わない'),
        ('計算：入力・設定・seed・実行基準日をそろえる', '2つの予測の集計単位と条件を確認する'),
        ('検査：差分・テスト・実画面・明暗の配色', '結果を確認してから受け渡す。公開は別の明示指示で行う'),
    ]),
}
# These figures supplement the detailed Markdown tables; they are not a second
# copy of commands or schemas. Commands remain in the Markdown source.
SECTION_FIGURES = {
    '責務と入出力': 'pipeline',
    '主なデータ形式': 'schema',
    '2つの予測と対応付け': 'predictions',
    '更新確認・エラー・再現性': 'reliability',
    '公開データを取得する場合': 'artifacts',
    '公開ページを生成する': 'page-builders',
    '既存データから再生成する': 'page-builders',
    '日付と作業範囲': 'dates',
    '先に状態を確認する': 'scope',
    '検査と受け渡し': 'reliability',
    '主なファイル': 'artifacts',
}
CSS = """
:root{color-scheme:light dark;--bg:#f2f6f9;--surface:#fff;--fg:#1d3042;--muted:#43566b;--link:#075d91;--line:#b2c3d1;--code:#eaf1f6;--accent:#075d91}
@media(prefers-color-scheme:dark){:root{--bg:#101a25;--surface:#182735;--fg:#eef5fb;--muted:#c1d2e1;--link:#96d5ff;--line:#63798c;--code:#243949;--accent:#96d5ff}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:17px/1.85 system-ui,sans-serif}header,main,footer{max-width:1100px;margin:auto;padding:24px 40px}header{padding-bottom:12px}nav{display:flex;gap:26px;flex-wrap:wrap}nav a[aria-current]{font-weight:750;text-decoration-thickness:3px}main{background:var(--surface);border:1px solid var(--line);border-radius:14px;padding-bottom:48px}h1{font-size:30px;line-height:1.5;margin:8px 0 22px}h2{font-size:24px;border-top:1px solid var(--line);padding-top:30px;margin-top:38px;scroll-margin-top:20px}h3{font-size:20px}p,ul,ol{margin:16px 0}li+li{margin-top:9px}a{color:var(--link);text-underline-offset:4px}a:hover{text-decoration-thickness:2px}a:focus-visible,summary:focus-visible{outline:3px solid var(--accent);outline-offset:5px}.eyebrow,footer{color:var(--muted);font-size:14px}.toc{border-left:4px solid var(--accent);padding:4px 24px;margin:26px 0}.toc ul{margin:8px 0}img{display:block;max-width:100%;height:auto;margin:22px auto;border-radius:8px}figure{margin:22px 0}figcaption{color:var(--muted);font-size:14px;text-align:center}table{border-collapse:collapse;width:100%;font-size:15px}th,td{border:1px solid var(--line);padding:12px;text-align:left;vertical-align:top;overflow-wrap:anywhere}th{background:var(--code)}.table-scroll{overflow-x:auto;margin:20px 0}code{background:var(--code);padding:2px 5px;border-radius:4px;overflow-wrap:anywhere;font-size:.88em}pre{background:var(--code);padding:20px;overflow-x:auto;border:1px solid var(--line);border-radius:8px;line-height:1.7}pre code{padding:0;overflow-wrap:normal}details{margin:20px 0;border:1px solid var(--line);border-radius:8px;padding:14px 18px}summary{cursor:pointer;font-weight:650}blockquote{margin:20px 0;border-left:4px solid var(--accent);padding:4px 20px;color:var(--muted)}
"""


def diagram(title, rows):
    height = 75 + len(rows) * 100
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="{height}" viewBox="0 0 1000 {height}" role="img" aria-labelledby="title"><title id="title">{escape(title)}</title><rect width="1000" height="{height}" fill="#fff"/><style>text{{font:19px sans-serif;fill:#203346}}.title{{font-weight:bold}}rect.box{{fill:#e8f4f8;stroke:#236b8e;stroke-width:2}}</style><text x="500" y="35" text-anchor="middle" class="title">{escape(title)}</text>']
    for i, (label, detail) in enumerate(rows):
        y = 55 + i * 100
        parts.extend([f'<rect class="box" x="40" y="{y}" width="920" height="70" rx="8"/>', f'<text x="500" y="{y+29}" text-anchor="middle">{escape(label)}</text>', f'<text x="500" y="{y+54}" text-anchor="middle">{escape(detail)}</text>'])
        if i < len(rows) - 1:
            parts.append(f'<path d="M500 {y+75}v16m-6-6 6 6 6-6" stroke="#236b8e" stroke-width="2" fill="none"/>')
    return ''.join(parts) + '</svg>'


def rebase_url(url, source, target):
    parsed = urlsplit(url)
    if parsed.scheme or parsed.netloc or not parsed.path:
        return url
    path = (source.parent / unquote(parsed.path)).resolve()
    path = PAGES.get(path, path)
    return urlunsplit(('', '', Path(os.path.relpath(path, target.parent)).as_posix(), parsed.query, parsed.fragment))


def render(source, target):
    text = source.read_text(encoding='utf-8')
    # GitHub displays Mermaid. The browser edition has the equivalent SVG above.
    text = re.sub(r'```mermaid\n.*?```', '', text, flags=re.S)
    soup = BeautifulSoup(markdown.markdown(text, extensions=['tables', 'fenced_code', 'toc', 'sane_lists'], extension_configs={'toc': {'slugify': slugify_unicode}}), 'html.parser')
    for element in soup.select('a[href], img[src]'):
        attribute = 'src' if element.name == 'img' else 'href'
        element[attribute] = rebase_url(element[attribute], source, target)
    # Keep plain-text URLs clickable without transforming code or attributes.
    for node in list(soup.find_all(string=True)):
        if node.find_parent(['a', 'code', 'pre', 'script', 'style']):
            continue
        if re.search(r'https?://', str(node)):
            linked = re.sub(r'(https?://[^\s<>]+)', r'<a href="\1">\1</a>', escape(str(node)))
            node.replace_with(BeautifulSoup(linked, 'html.parser'))
    # The remote badge is a historical timestamp, not a dependency for reading
    # the local guide. Retain it as text and a link instead of a remote image.
    for img in list(soup.select('img[src^="https://img.shields.io/"]')):
        img.replace_with(soup.new_string('公開サイトの更新日表示'))
    for heading in soup.find_all('h2'):
        name = SECTION_FIGURES.get(heading.get_text())
        if name:
            figure = soup.new_tag('figure')
            img = soup.new_tag('img', src=f'diagrams/{name}.svg', alt=DIAGRAMS[name][0])
            figure.append(img)
            heading.insert_after(figure)
    for table in soup.find_all('table'):
        wrapper = soup.new_tag('div', attrs={'class': 'table-scroll'})
        table.wrap(wrapper)
    title = soup.h1.get_text()
    headings = ''.join(f'<li><a href="#{escape(h["id"])}">{escape(h.get_text())}</a></li>' for h in soup.find_all('h2'))
    navigation = ''.join(f'<a href="{page.name}"' + (' aria-current="page"' if target == page else '') + f'>{label}</a>' for page, label in zip(PAGES.values(), ['入口', '構成と入出力', '更新と検査']))
    h1 = str(soup.h1)
    soup.h1.decompose()
    return f'<!doctype html>\n<html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>{escape(title)}</title><style>{CSS}</style></head><body><header><p class="eyebrow">RETINA ROADMAP · 開発資料 / 基準 f2cb30d</p><nav aria-label="開発資料">{navigation}</nav></header><main>{h1}<nav class="toc" aria-label="このページの目次"><ul>{headings}</ul></nav>{soup}</main><footer>正本: <a href="{escape(os.path.relpath(source, target.parent))}">{escape(str(source.relative_to(ROOT)))}</a> · scripts/build_pipeline_docs.py で再生成 · 公開サイトの生成・医療データ取得は行わない</footer></body></html>\n'


def main():
    diagrams = ROOT / 'docs/diagrams'
    diagrams.mkdir(exist_ok=True)
    for name, (title, rows) in DIAGRAMS.items():
        (diagrams / f'{name}.svg').write_text(diagram(title, rows), encoding='utf-8')
    for source, target in PAGES.items():
        target.write_text(render(source, target), encoding='utf-8')
        print(f'{source.relative_to(ROOT)} -> {target.relative_to(ROOT)}')


if __name__ == '__main__':
    main()
