#!/usr/bin/env python3
"""
目的逆算型「自立生活ブループリント」HTML生成スクリプト

「治療・サイボーグ・AIメガネ・住環境・仕事・制度」を手段ごとにバラバラに見るのではなく、
本来の目的である「目が悪くてもひとりで自立して生活できること」から逆算し、
6つの生活機能ごとに『現時点の有効性・根拠・残る穴・埋める手順』を評価・統合した
WCAG AA 準拠の HTML ブループリントを生成する。

実行例:
  uv run --with pyyaml python src/analysis/build_independence_blueprint.py
"""

from __future__ import annotations

import html
import json
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

BLUEPRINT_YAML = Path("config/independence_blueprint.yaml")
RESULTS_DIR = Path("results")
TRIAL_JSON = RESULTS_DIR / "personal_trial_matches.json"
REPURP_JSON = RESULTS_DIR / "repurposing_candidates.json"
ARRIVAL_JSON = RESULTS_DIR / "arrival_probability.json"


def _load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def load_blueprint(path: Path = BLUEPRINT_YAML) -> dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"ブループリント設定が見つかりません: {path}")
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def _level_badge(level: str, label: str) -> str:
    cls_map = {
        "high": "badge-high",
        "medium": "badge-med",
        "uncertain": "badge-uncertain",
    }
    cls = cls_map.get(level, "badge-med")
    return f'<span class="badge {cls}">{html.escape(label)}</span>'


def render_html(
    blueprint: dict[str, Any],
    trial_data: dict[str, Any],
    repurp_data: dict[str, Any],
    arrival_data: dict[str, Any],
) -> str:
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    domains = blueprint.get("domains", [])
    roadmap = blueprint.get("action_roadmap", [])

    high_count = sum(1 for d in domains if d.get("effectiveness_level") == "high")
    med_count = sum(1 for d in domains if d.get("effectiveness_level") == "medium")
    unc_count = sum(1 for d in domains if d.get("effectiveness_level") == "uncertain")

    t_sum = trial_data.get("summary", {})
    novel_count = len(repurp_data.get("novel_repurposing_hits", []))

    years = arrival_data.get("years", [])
    slow = arrival_data.get("groups", {}).get("slow_any", {})
    us_2031 = "未算出"
    if 2031 in years:
        idx = years.index(2031)
        g = slow.get("general", {}).get("us", [])
        h = slow.get("rp_history", {}).get("us", [])
        if idx < len(g) and idx < len(h):
            us_2031 = f"{h[idx]*100:.1f}%〜{g[idx]*100:.1f}%"

    domain_rows = []
    for d in domains:
        domain_rows.append(
            f"""
            <tr>
              <td>
                <strong>{html.escape(d.get('name', ''))}</strong><br>
                {_level_badge(d.get('effectiveness_level', ''), d.get('current_effectiveness', ''))}<br>
                <span class="sub">準備時期: {html.escape(d.get('timeline_readiness', ''))}</span>
              </td>
              <td>{html.escape(d.get('evidence', ''))}</td>
              <td>{html.escape(d.get('remaining_gaps', ''))}</td>
              <td><strong>{html.escape(d.get('how_to_close', ''))}</strong></td>
            </tr>
            """
        )

    roadmap_cards = []
    for step in roadmap:
        items_html = "".join(
            f"<li>{html.escape(it)}</li>" for it in step.get("items", [])
        )
        roadmap_cards.append(
            f"""
            <div class="card">
              <h3>{html.escape(step.get('phase', ''))}</h3>
              <ul>{items_html}</ul>
            </div>
            """
        )

    return f"""<!DOCTYPE html>
<html lang="ja">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>目的逆算：目が悪くても自立して生活するためのブループリント</title>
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
      line-height: 1.68;
    }}
    .container {{ max-width: 1200px; margin: 0 auto; padding: 28px 20px 64px; }}
    header {{
      background: #0f172a;
      color: #f8fafc;
      border-radius: 12px;
      padding: 26px 28px;
      margin-bottom: 22px;
    }}
    header h1 {{ margin: 0 0 8px; font-size: 1.6rem; }}
    header p {{ margin: 4px 0; color: #cbd5e1; font-size: 0.94rem; }}
    .verdict {{
      background: #f0fdf4;
      border: 2px solid #15803d;
      color: #14532d;
      border-radius: 10px;
      padding: 18px 22px;
      margin-bottom: 24px;
    }}
    .verdict h2 {{ margin: 0 0 8px; font-size: 1.2rem; border: none; padding: 0; color: #14532d; }}
    h2 {{ margin: 28px 0 12px; font-size: 1.25rem; border-bottom: 2px solid var(--border); padding-bottom: 6px; }}
    h3 {{ margin: 0 0 10px; font-size: 1.05rem; color: var(--accent); }}
    .kpi-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
      gap: 14px;
      margin-bottom: 24px;
    }}
    .kpi {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 16px;
    }}
    .kpi-label {{ color: var(--muted); font-size: 0.85rem; }}
    .kpi-val {{ font-size: 1.45rem; font-weight: 700; color: var(--accent); margin-top: 4px; }}
    .table-wrap {{
      overflow-x: auto;
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 10px;
    }}
    table {{ width: 100%; border-collapse: collapse; font-size: 0.92rem; }}
    th, td {{ padding: 12px 14px; border-bottom: 1px solid var(--border); text-align: left; vertical-align: top; }}
    th {{ background: #f1f5f9; font-weight: 700; white-space: nowrap; }}
    tr:last-child td {{ border-bottom: none; }}
    .badge {{
      display: inline-block;
      padding: 3px 9px;
      border-radius: 999px;
      font-size: 0.78rem;
      font-weight: 700;
      margin: 4px 0;
    }}
    .badge-high {{ background: #166534; color: #ffffff; }}
    .badge-med {{ background: #92400e; color: #ffffff; }}
    .badge-uncertain {{ background: #334155; color: #ffffff; }}
    .card-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(310px, 1fr));
      gap: 16px;
    }}
    .card {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 18px;
    }}
    ul {{ padding-left: 20px; margin: 0; }}
    li {{ margin-bottom: 8px; }}
    .sub {{ color: var(--muted); font-size: 0.84rem; }}
    .nav-links {{
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
      margin-top: 24px;
    }}
    .btn {{
      display: inline-block;
      background: var(--accent);
      color: #ffffff;
      text-decoration: none;
      padding: 9px 16px;
      border-radius: 7px;
      font-weight: 700;
      font-size: 0.9rem;
    }}
    .btn-sub {{
      background: #0f766e;
    }}
  </style>
</head>
<body>
  <div class="container">
    <header>
      <h1>目的逆算：目が悪くても自立して生活するためのブループリント</h1>
      <p>更新日時: {html.escape(now_str)} / 最終目的: {html.escape(blueprint.get('mission', ''))}</p>
    </header>

    <div class="verdict">
      <h2>結論：目的（自立して生活すること）は達成できるのか？</h2>
      <p style="margin:0;">
        <strong>はい、医療（薬・遺伝子治療）が間に合うかどうかに100%賭けなくても、生活機能の6領域を分解して手を打てば、自立生活の達成確率は極めて高くできます。</strong><br>
        6領域のうち<strong>「仕事・家事・手続き」の3領域は今の技術と仕組みですでに実用レベル</strong>に達しています。最大の難所は<strong>「初めての場所での単独移動」と「災害・停電時の安全」</strong>ですが、視力がある今のうちに訓練・デバイス・オフライン対策を準備すれば穴を埋められます。そして<strong>「医療（国内外の治験・承認薬）」は当たれば全体を劇的に楽にする切り札</strong>として並行で狙います。
      </p>
    </div>

    <div class="kpi-grid">
      <div class="kpi">
        <div class="kpi-label">すでに実用レベルで自立可能な領域</div>
        <div class="kpi-val">{high_count} / {len(domains)} 領域</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">対策で穴を埋めるべき難所（移動・安全）</div>
        <div class="kpi-val">{med_count} / {len(domains)} 領域</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">医療（不確実だが切り札）の2031年米国確率</div>
        <div class="kpi-val" style="font-size:1.15rem;">{html.escape(us_2031)}</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">現在自動監視中の治験・AI探索候補</div>
        <div class="kpi-val" style="font-size:1.1rem;">米欧トップ {t_sum.get('global_center_trials', 0)}件 / 新規既存薬 {novel_count}件</div>
      </div>
    </div>

    <section>
      <h2>📊 自立生活の6領域：有効性・根拠・残る穴・埋める具体策</h2>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>生活機能 / 現在の有効性</th>
              <th>なぜそう言えるか（根拠）</th>
              <th>まだ残る穴（弱点）</th>
              <th>穴を埋める具体策</th>
            </tr>
          </thead>
          <tbody>
            {''.join(domain_rows)}
          </tbody>
        </table>
      </div>
    </section>

    <section>
      <h2>🗓️ 目的を達成するための実行ロードマップ（優先順）</h2>
      <div class="card-grid">
        {''.join(roadmap_cards)}
      </div>
    </section>

    <section>
      <h2>🔗 実務ツールへの直接リンク</h2>
      <div class="nav-links">
        <a class="btn" href="mission_dashboard.html">作戦司令室（全体サマリー）</a>
        <a class="btn btn-sub" href="personal_trial_matches.html">国内＋米欧トップ施設の治験＆英語雛形</a>
        <a class="btn btn-sub" href="repurposing_candidates.html">AI既存薬転用スカウト（抄録マイニング）</a>
        <a class="btn btn-sub" href="assistive_tech_guide.html">AIメガネ・視覚支援デバイスガイド</a>
      </div>
    </section>
  </div>
</body>
</html>
"""


def run() -> Path:
    blueprint = load_blueprint()
    trial_data = _load_json(TRIAL_JSON)
    repurp_data = _load_json(REPURP_JSON)
    arrival_data = _load_json(ARRIVAL_JSON)

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out_path = RESULTS_DIR / "independence_blueprint.html"
    out_path.write_text(
        render_html(blueprint, trial_data, repurp_data, arrival_data),
        encoding="utf-8",
    )
    return out_path


def main() -> None:
    out_path = run()
    print(f"完了: 目的逆算・自立生活ブループリントを生成しました -> {out_path}")


if __name__ == "__main__":
    main()
