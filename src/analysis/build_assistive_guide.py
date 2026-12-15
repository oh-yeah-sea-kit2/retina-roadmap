#!/usr/bin/env python3
"""
AIメガネ・視覚支援デバイス（自立生活防衛）ガイド生成スクリプト

config/assistive_tech_catalog.yaml から、進行段階別のAIスマートグラス・暗所支援眼鏡・
歩行ナビ・公的給付制度（日常生活用具給付）をまとめた WCAG AA 準拠 HTML ガイドを生成する。

実行例:
  uv run --with pyyaml python src/analysis/build_assistive_guide.py
"""

from __future__ import annotations

import html
from pathlib import Path
from typing import Any

import yaml

CATALOG_PATH = Path("config/assistive_tech_catalog.yaml")
RESULTS_DIR = Path("results")


def load_catalog(path: Path = CATALOG_PATH) -> dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"カタログファイルが見つかりません: {path}")
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def render_html(catalog: dict[str, Any]) -> str:
    updated = str(catalog.get("updated_at", ""))
    categories = catalog.get("categories", [])

    sections = []
    for cat in categories:
        cards = []
        for dev in cat.get("devices", []):
            url = dev.get("url", "")
            link_html = (
                f'<p><a href="{html.escape(url)}" target="_blank" rel="noopener">公式サイトで最新仕様を確認</a></p>'
                if url
                else ""
            )
            cards.append(
                f"""
                <div class="card">
                  <div class="card-head">
                    <strong>{html.escape(dev.get('name', ''))}</strong>
                    <span class="badge badge-price">{html.escape(dev.get('price_range', ''))}</span>
                  </div>
                  <p><strong>強み：</strong>{html.escape(dev.get('strengths', ''))}</p>
                  <p class="sub"><strong>確認すべき点・限界：</strong>{html.escape(dev.get('limitations', ''))}</p>
                  {link_html}
                </div>
                """
            )
        sections.append(
            f"""
            <section>
              <h2>{html.escape(cat.get('title', ''))}</h2>
              <p class="sub">主な対象段階: {html.escape(cat.get('stage_fit', ''))}</p>
              <div class="card-grid">
                {''.join(cards)}
              </div>
            </section>
            """
        )

    return f"""<!DOCTYPE html>
<html lang="ja">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>RP 自立生活防衛ガイド：AIメガネ・視覚支援デバイス</title>
  <style>
    :root {{
      --bg: #f8fafc;
      --surface: #ffffff;
      --text: #0f172a;
      --muted: #475569;
      --border: #cbd5e1;
      --accent: #1d4ed8;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Hiragino Sans", "Noto Sans JP", sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.65;
    }}
    .container {{ max-width: 1180px; margin: 0 auto; padding: 28px 20px 64px; }}
    header {{
      background: #0f172a;
      color: #f8fafc;
      border-radius: 12px;
      padding: 24px 28px;
      margin-bottom: 22px;
    }}
    header h1 {{ margin: 0 0 8px; font-size: 1.55rem; }}
    header p {{ margin: 4px 0; color: #cbd5e1; font-size: 0.93rem; }}
    h2 {{ margin: 28px 0 8px; font-size: 1.22rem; border-bottom: 2px solid var(--border); padding-bottom: 6px; }}
    .info-box {{
      background: #eff6ff;
      border: 1px solid #1d4ed8;
      color: #1e3a8a;
      border-radius: 10px;
      padding: 16px 20px;
      margin-bottom: 22px;
    }}
    .card-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(320px, 1fr));
      gap: 16px;
      margin-top: 12px;
    }}
    .card {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 18px;
    }}
    .card-head {{
      display: flex;
      justify-content: space-between;
      align-items: flex-start;
      gap: 10px;
      flex-wrap: wrap;
      margin-bottom: 10px;
    }}
    .badge {{
      display: inline-block;
      padding: 3px 10px;
      border-radius: 999px;
      font-size: 0.78rem;
      font-weight: 700;
    }}
    .badge-price {{ background: #0f766e; color: #ffffff; }}
    .sub {{ color: var(--muted); font-size: 0.88rem; }}
    a {{ color: var(--accent); text-decoration: underline; }}
    .custom-box {{
      background: #f0fdf4;
      border: 1px solid #15803d;
      color: #14532d;
      border-radius: 10px;
      padding: 18px 20px;
      margin-top: 28px;
    }}
  </style>
</head>
<body>
  <div class="container">
    <header>
      <h1>AIメガネ・視覚支援デバイス 自立生活防衛ガイド</h1>
      <p>最終確認日: {html.escape(updated)} / 目的: 進行しても「ひとりで生活・仕事・外出できる環境」を治療と並行して構築する</p>
    </header>

    <div class="info-box">
      <strong>なぜ治療と並行してAIメガネを準備するのか：</strong>
      新薬や遺伝子治療の承認には不確実性がありますが、AIスマートグラス・マルチモーダルAI・歩行ナビは<strong>すでに存在し、毎年急速に進化</strong>しています。視力が残っている今のうちから操作に慣れておくことで、「万が一進行しても自立を失わない」という圧倒的な安心感と実務力を確保できます。
    </div>

    {''.join(sections)}

    <section class="custom-box">
      <h2 style="margin-top:0; border-bottom-color:#86efac;">🛠️ 次の拡張余地：自分の生活に特化したカスタムAI支援</h2>
      <p>市販のAIメガネに加えて、カメラ付きウェアラブル＋リアルタイム音声AI（Gemini Live / OpenAI Realtime等）を組み合わせれば、<strong>「自分の部屋の物の場所」「買い物・賞味期限」「PC画面の補助」「外出時の危険検知」</strong>など、自分の生活導線に最適化した専用アシスタントを自作することも可能です。</p>
      <p style="margin-bottom:0;"><strong>公的制度の活用：</strong>暗所支援眼鏡や拡大読書器などは自治体の「障害者日常生活用具給付事業」の対象になる場合があります。購入前に必ず市区町村の障害福祉課や視覚障害者総合支援センターで対象品目と自己負担額（原則1割等）を確認してください。</p>
    </section>
  </div>
</body>
</html>
"""


def run() -> Path:
    catalog = load_catalog()
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out_path = RESULTS_DIR / "assistive_tech_guide.html"
    out_path.write_text(render_html(catalog), encoding="utf-8")
    return out_path


def main() -> None:
    out_path = run()
    print(f"完了: AIメガネ・視覚支援デバイスガイドを生成しました -> {out_path}")


if __name__ == "__main__":
    main()
