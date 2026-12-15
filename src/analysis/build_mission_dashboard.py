#!/usr/bin/env python3
"""
RP ミッション作戦司令室（統合ダッシュボード）生成スクリプト

Goal 1（自分の最速アクセス権：遺伝子検査・国内治験）、
Goal 2（AI既存薬転用スカウト＋抄録マイニングによる新規発見）、
Goal 3（研究・治験のボトルネック支援と外部接点）
の現在地を 1 枚の WCAG AA 準拠 HTML ダッシュボードに統合する。

実行例:
  uv run python src/analysis/build_mission_dashboard.py
"""

from __future__ import annotations

import html
import json
from datetime import datetime
from pathlib import Path
from typing import Any

RESULTS_DIR = Path("results")
TRIAL_JSON = RESULTS_DIR / "personal_trial_matches.json"
REPURP_JSON = RESULTS_DIR / "repurposing_candidates.json"
ARRIVAL_JSON = RESULTS_DIR / "arrival_probability.json"


def _load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _extract_arrival_horizon(arrival: dict[str, Any]) -> dict[str, str]:
    """2031年（5年後）と2036年（10年後）の米国・日本到達確率（型不問・進行抑制）を取り出す。"""
    years = arrival.get("years", [])
    groups = arrival.get("groups", {})
    slow = groups.get("slow_any", {})
    out: dict[str, str] = {}
    for target_year in (2031, 2036):
        if target_year in years:
            idx = years.index(target_year)
            for reg in ("us", "japan"):
                gen = slow.get("general", {}).get(reg, [])
                hist = slow.get("rp_history", {}).get(reg, [])
                if idx < len(gen) and idx < len(hist):
                    out[f"{reg}_{target_year}"] = f"{hist[idx]*100:.1f}%〜{gen[idx]*100:.1f}%"
    return out


def render_dashboard(
    trial_data: dict[str, Any],
    repurp_data: dict[str, Any],
    arrival_data: dict[str, Any],
) -> str:
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    gene = trial_data.get("gene", "unknown")
    gene_label = "未確定（これから検査）" if str(gene).lower() in ("", "unknown") else str(gene).upper()

    t_sum = trial_data.get("summary", {})
    jp_trials = trial_data.get("matched", {}).get("japan_trials", [])
    bci_watch = trial_data.get("bci_visual_watch", {})
    novel_hits = repurp_data.get("novel_repurposing_hits", [])
    top_candidates = repurp_data.get("candidates", [])[:5]
    horizon = _extract_arrival_horizon(arrival_data)

    jp_list_html = "".join(
        f'<li><a href="{html.escape(t["url"])}" target="_blank" rel="noopener">{html.escape(t["nct_id"])}</a> '
        f'<span class="badge badge-active">{html.escape(t["status"])}</span> '
        f'<strong>{html.escape(t["title"])}</strong></li>'
        for t in jp_trials
    ) or '<li class="muted">ClinicalTrials.gov上で日本施設ありの試験なし</li>'

    novel_list_html = "".join(
        f'<li><strong>{html.escape(h["drug_name"])}</strong> '
        f'（抄録言及 {h["mention_count"]}件 / モデル: {html.escape(", ".join(h["models"]) or "記載なし")}）'
        f'<br><span class="sub">{html.escape(h["approved_use"])}</span></li>'
        for h in novel_hits[:6]
    ) or '<li class="muted">未追跡候補の抽出結果なし</li>'

    cand_list_html = "".join(
        f'<li><strong>{html.escape(c["name"])}</strong> '
        f'<span class="badge badge-info">{html.escape(c["evidence_tier"])}</span> '
        f'<span class="sub">PubMed {c["pubmed_total"]}件 / CT.gov {c["ct_total"]}件</span></li>'
        for c in top_candidates
    ) or '<li class="muted">評価データなし</li>'

    return f"""<!DOCTYPE html>
<html lang="ja">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>RP 5〜10年防衛ミッション作戦司令室</title>
  <style>
    :root {{
      --bg: #f8fafc;
      --surface: #ffffff;
      --text: #0f172a;
      --muted: #475569;
      --border: #cbd5e1;
      --accent: #1d4ed8;
      --teal: #0f766e;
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
      margin-bottom: 24px;
    }}
    header h1 {{ margin: 0 0 8px; font-size: 1.6rem; }}
    header p {{ margin: 4px 0; color: #cbd5e1; font-size: 0.94rem; }}
    .north-star {{
      background: #eff6ff;
      border: 1px solid #1d4ed8;
      color: #1e3a8a;
      border-radius: 10px;
      padding: 16px 20px;
      margin-bottom: 24px;
    }}
    .grid-3 {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(320px, 1fr));
      gap: 18px;
      margin-bottom: 24px;
    }}
    .card {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 20px;
    }}
    .card h2 {{
      margin: 0 0 10px;
      font-size: 1.15rem;
      border-bottom: 2px solid var(--border);
      padding-bottom: 6px;
    }}
    .kpi-row {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(190px, 1fr));
      gap: 12px;
      margin-bottom: 24px;
    }}
    .kpi {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 14px 16px;
    }}
    .kpi-label {{ color: var(--muted); font-size: 0.84rem; }}
    .kpi-val {{ font-size: 1.45rem; font-weight: 700; color: var(--accent); margin-top: 4px; }}
    a {{ color: var(--accent); text-decoration: underline; }}
    .btn-link {{
      display: inline-block;
      margin-top: 10px;
      background: var(--accent);
      color: #ffffff;
      text-decoration: none;
      padding: 8px 14px;
      border-radius: 6px;
      font-weight: 700;
      font-size: 0.88rem;
    }}
    .sub {{ color: var(--muted); font-size: 0.84rem; }}
    .muted {{ color: var(--muted); }}
    ul {{ padding-left: 20px; margin: 8px 0; }}
    li {{ margin-bottom: 8px; }}
    .badge {{
      display: inline-block;
      padding: 2px 8px;
      border-radius: 999px;
      font-size: 0.74rem;
      font-weight: 700;
    }}
    .badge-active {{ background: #166534; color: #ffffff; }}
    .badge-info {{ background: #0f766e; color: #ffffff; }}
    .non-goals {{
      background: #fffbeb;
      border: 1px solid #b45309;
      color: #78350f;
      border-radius: 10px;
      padding: 16px 20px;
    }}
  </style>
</head>
<body>
  <div class="container">
    <header>
      <h1>RP 5〜10年防衛ミッション 作戦司令室</h1>
      <p>更新日時: {html.escape(now_str)} / 現在の遺伝子型設定: <strong>{html.escape(gene_label)}</strong></p>
    </header>

    <div class="north-star">
      <strong>最終目的（North Star）：</strong>2031〜2036年までに網膜色素変性症による失明・自立喪失を防ぐ現実的な治療選択肢へ到達し、同時に「目が悪くてもひとりで自立して生活できる状態」を確実に構築すること。
      <div style="margin-top:10px;">
        <a class="btn-link" style="margin-top:0;" href="independence_blueprint.html">目的逆算：自立生活ブループリント（6領域の有効性・穴・対策）を開く</a>
      </div>
    </div>

    <div class="kpi-row">
      <div class="kpi">
        <div class="kpi-label">国内 / 米欧トップ施設 試験</div>
        <div class="kpi-val">{t_sum.get('japan_trials', 0)}件 / {t_sum.get('global_center_trials', 0)}件</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">型不問・進行抑制 (A軸)</div>
        <div class="kpi-val">{t_sum.get('agnostic_slow', 0)}件</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">抄録から自動発見した既存薬</div>
        <div class="kpi-val">{len(novel_hits)}候補</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">進行抑制薬 2031年到達確率（米 / 日）</div>
        <div class="kpi-val" style="font-size:1.0rem;">米国: {html.escape(horizon.get('us_2031', '未算出'))}<br>日本: {html.escape(horizon.get('japan_2031', '未算出'))}</div>
      </div>
    </div>

    <div class="grid-3">
      <section class="card">
        <h2>Goal 1：自分の最速アクセス権を確保する（国内＋海外）</h2>
        <p class="sub">遺伝子検査で型を確定し、自然経過レジストリ登録＋国内・米欧トップ施設の治験監視を回す。</p>
        <ul>
          <li><strong>最優先アクション</strong>：眼科で網膜疾患パネル検査・JRPRP登録の相談＋英語医療記録の整備</li>
          <li><strong>海外渡航アクセス</strong>：米欧トップ施設（{t_sum.get('global_center_trials', 0)}件実施中）へ自費相談できる英語雛形を用意済み</li>
          <li><strong>国内試験の最新状況</strong>：<ul>{jp_list_html}</ul></li>
        </ul>
        <a class="btn-link" href="personal_trial_matches.html">治験マッチング＆米欧窓口・英語雛形を開く</a>
      </section>

      <section class="card">
        <h2>Goal 2：AIで既存薬転用候補を掘り当てる</h2>
        <p class="sub">5〜10年枠に間に合う「既存承認薬転用・併用療法」を一次論文抄録から自動発見。</p>
        <p><strong>抄録マイニングの新規発見（上位）：</strong></p>
        <ul>{novel_list_html}</ul>
        <p><strong>既知主要候補（上位）：</strong></p>
        <ul>{cand_list_html}</ul>
        <a class="btn-link" href="repurposing_candidates.html">既存薬転用スカウト詳細を開く</a>
      </section>

      <section class="card">
        <h2>Goal 3：研究の詰まりを技術で肩代わりする</h2>
        <p class="sub">「外から眺めるサイト」から「研究者・患者会と一緒に動かす道具」へ。</p>
        <ul>
          <li><strong>被験者募集の加速</strong>：国内・型別の治験自動監視ツールを継続稼働</li>
          <li><strong>研究者への持ち込み準備</strong>：抄録マイニング上位候補から「仮説ブリーフ」を1枚作成</li>
          <li><strong>外部接点</strong>：JRPS・専門外来の受診時に「AI/データ基盤で手伝える当事者」として相談</li>
          <li><strong>最終保険ウォッチ（Neuralink Blindsight）</strong>：CT.gov視覚系ヒト試験登録 <strong>{bci_watch.get('ct_gov_registered_count', 0)}件</strong>（<a href="{html.escape(bci_watch.get('registry_url', 'https://neuralink.com/patient-registry/'))}" target="_blank" rel="noopener">公式Registry</a>）</li>
        </ul>
        <a class="btn-link" href="../docs/public/index.html">公開ロードマップサイトを開く</a>
      </section>

      <section class="card">
        <h2>Goal 4：AIメガネ等で自立生活を防衛する</h2>
        <p class="sub">医療の承認を待たず、進行しても「ひとりで生活・仕事・外出できる環境」を今から構築。</p>
        <ul>
          <li><strong>AIスマートグラス</strong>：Ray-Ban Meta (+Be My Eyes) / Ally Solos / Envision Glasses</li>
          <li><strong>暗所・歩行支援</strong>：暗所支援眼鏡（日常生活用具給付対象）＋足元振動ナビ（あしらせ）</li>
          <li><strong>カスタム拡張</strong>：自分の生活・仕事導線に特化したリアルタイム音声AI支援の自作</li>
        </ul>
        <a class="btn-link" href="assistive_tech_guide.html">AIメガネ・視覚支援ガイドを開く</a>
      </section>
    </div>

    <div class="non-goals">
      <strong>やらないこと（時間泥棒を防ぐルール）：</strong>
      ①公開予測サイトの過度な装飾やモンテカルロの細かい微調整（月次保守のみ） /
      ②ゼロからの新規創薬（10〜15年コース）への個人リソース投入 /
      ③根拠未確認の既存薬・サプリの自己判断服用（必ず主治医・研究者と確認）。
    </div>
  </div>
</body>
</html>
"""


def run() -> Path:
    trial_data = _load_json(TRIAL_JSON)
    repurp_data = _load_json(REPURP_JSON)
    arrival_data = _load_json(ARRIVAL_JSON)

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out_path = RESULTS_DIR / "mission_dashboard.html"
    out_path.write_text(
        render_dashboard(trial_data, repurp_data, arrival_data),
        encoding="utf-8",
    )
    return out_path


def main() -> None:
    out_path = run()
    print(f"完了: ミッション作戦司令室を生成しました -> {out_path}")


if __name__ == "__main__":
    main()
