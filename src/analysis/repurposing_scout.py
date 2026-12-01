#!/usr/bin/env python3
"""
ドラッグ・リポジショニング（既存承認薬転用）探索パイプライン v2（抄録マイニング対応）

5〜10年の時間軸で現実的に臨床応用へ届きうる「既存承認薬・臨床段階の保護成分」を
PubMed E-utilities API（esearch / esummary / efetch XML抄録）と
ClinicalTrials.gov API v2 の一次情報から自動スクリーニングし、
  1. 構造化スクリーニング（代表的既存薬13候補の比較＋要注意事例）
  2. 抄録マイニングによる「未追跡の既存承認薬・併用療法」の自動発見
を実行して JSON および WCAG AA 準拠の HTML レポートを生成する。

※本スクリプトの出力は研究探索・主治医や研究者との議論用であり、医学的助言ではありません。
  記載された薬剤を自己判断で服用しないでください。

実行例:
  uv run --with requests python src/analysis/repurposing_scout.py
  uv run --with requests python src/analysis/repurposing_scout.py --offline
"""

from __future__ import annotations

import argparse
import html
import json
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path
from typing import Any

import requests

PUBMED_ESEARCH = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
PUBMED_ESUMMARY = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi"
PUBMED_EFETCH = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"
CT_GOV_URL = "https://clinicaltrials.gov/api/v2/studies"

RAW_DIR = Path("data/raw/repurposing")
RESULTS_DIR = Path("results")

# 構造化スクリーニング対象の既存承認薬・保護候補
# 過去試験で陰性・有害だった対照例（バルプロ酸など）も意図的に含め、バイアスを防ぐ
CANDIDATE_DRUGS: list[dict[str, Any]] = [
    {
        "id": "nac",
        "name": "N-アセチルシステイン (NAC)",
        "query_term": '"acetylcysteine"[Title/Abstract] OR "N-acetylcysteine"[Title/Abstract]',
        "ct_term": "N-acetylcysteine",
        "mechanism": "酸化ストレス抑制（グルタチオン前駆体・錐体細胞保護）",
        "approved_use": "アセトアミノフェン中毒解毒剤・去痰薬（既存承認薬）",
        "caution_flag": False,
        "notes": "Johns Hopkins主導のPhase 3試験（NAC Attack, 485名）が進行中。既存薬転用の最前線。",
    },
    {
        "id": "pitavastatin",
        "name": "ピタバスタチン（スタチン系）",
        "query_term": '"pitavastatin"[Title/Abstract] OR "statin"[Title/Abstract] OR "simvastatin"[Title/Abstract]',
        "ct_term": "pitavastatin",
        "mechanism": "抗炎症・血管保護・網膜変性抑制（PLGAナノ粒子による徐放化）",
        "approved_use": "高コレステロール血症治療薬（既存承認薬）",
        "caution_flag": False,
        "notes": "九州大学病院でSENTAN-PVS-NPの第I相医師主導治験（jRCT2071260006 / NCT07774975）が募集中。",
    },
    {
        "id": "naca",
        "name": "N-アセチルシステインアミド (NACA / NPI-001)",
        "query_term": '"N-acetylcysteine amide"[Title/Abstract] OR "NPI-001"[Title/Abstract]',
        "ct_term": "NPI-001",
        "mechanism": "高透過性抗酸化剤（血液網膜関門通過性を高めたNAC誘導体）",
        "approved_use": "臨床開発中（FDA Breakthrough Therapy指定）",
        "caution_flag": False,
        "notes": "SLO-RP Phase 1/2で光受容体喪失抑制を示唆、Phase 2/3確認試験を準備中。",
    },
    {
        "id": "tudca",
        "name": "TUDCA / UDCA（ウルソデオキシコール酸系）",
        "query_term": '"TUDCA"[Title/Abstract] OR "tauroursodeoxycholic"[Title/Abstract] OR "ursodeoxycholic"[Title/Abstract]',
        "ct_term": "tauroursodeoxycholic",
        "mechanism": "小胞体（ER）ストレス軽減・アポトーシス抑制（化学シャペロン）",
        "approved_use": "UDCAは胆石・肝疾患治療薬として既存承認",
        "caution_flag": False,
        "notes": "複数のRP動物モデル（rd10, P23H等）で視細胞保護の再現報告が多い代表的な転用候補。",
    },
    {
        "id": "metformin",
        "name": "メトホルミン (Metformin)",
        "query_term": '"metformin"[Title/Abstract]',
        "ct_term": "metformin",
        "mechanism": "AMPK活性化・エネルギー代謝改善・小胞体ストレス緩和",
        "approved_use": "2型糖尿病治療薬（歴史が長く安価な既存承認薬）",
        "caution_flag": False,
        "notes": "RHO P23H等のモデルで網膜変性抑制が報告。一部モデルでは効果が限定的な報告もあり型依存性に注意。",
    },
    {
        "id": "minocycline",
        "name": "ミノサイクリン (Minocycline)",
        "query_term": '"minocycline"[Title/Abstract]',
        "ct_term": "minocycline",
        "mechanism": "ミクログリア活性化抑制・神経炎症抑制・抗アポトーシス",
        "approved_use": "テトラサイクリン系抗菌薬（既存承認薬）",
        "caution_flag": False,
        "notes": "網膜の二次的炎症を抑えるアプローチ。長期投与時の副作用（色素沈着等）の評価が課題。",
    },
    {
        "id": "nicotinamide",
        "name": "ニコチンアミド（ビタミンB3）",
        "query_term": '"nicotinamide"[Title/Abstract] OR "niacinamide"[Title/Abstract]',
        "ct_term": "nicotinamide",
        "mechanism": "NAD+補充・ミトコンドリア代謝保護・神経保護",
        "approved_use": "ビタミン製剤（緑内障で大規模臨床試験が進行中）",
        "caution_flag": False,
        "notes": "緑内障での神経保護エビデンスが先行。RPでもNAD+代謝低下に着目した研究が進行。",
    },
    {
        "id": "rapamycin",
        "name": "ラパマイシン / シロリムス (Rapamycin / Sirolimus)",
        "query_term": '"rapamycin"[Title/Abstract] OR "sirolimus"[Title/Abstract]',
        "ct_term": "sirolimus",
        "mechanism": "mTOR阻害・オートファジー誘導による異常タンパク質除去",
        "approved_use": "免疫抑制薬・リンパ脈管筋腫症治療薬（既存承認薬）",
        "caution_flag": False,
        "notes": "ミスフォールディング型（RHO等）での異常タンパク質除去に期待される一方、全身副作用の管理が必要。",
    },
    {
        "id": "4pba",
        "name": "4-フェニル酪酸 (4-PBA / Sodium phenylbutyrate)",
        "query_term": '"phenylbutyrate"[Title/Abstract] OR "4-PBA"[Title/Abstract]',
        "ct_term": "phenylbutyrate",
        "mechanism": "化学シャペロン（小胞体ストレス抑制・タンパク質折りたたみ補助）",
        "approved_use": "尿素サイクル異常症治療薬（既存承認薬）",
        "caution_flag": False,
        "notes": "異常タンパク質蓄積が原因となる優性遺伝型RP（RHO等）で前臨床報告あり。",
    },
    {
        "id": "edaravone",
        "name": "エダラボン (Edaravone)",
        "query_term": '"edaravone"[Title/Abstract]',
        "ct_term": "edaravone",
        "mechanism": "フリーラジカル消去・酸化ストレス抑制",
        "approved_use": "脳梗塞・ALS治療薬（日本発の既存承認薬）",
        "caution_flag": False,
        "notes": "日本発の神経保護薬。光障害や網膜変性動物モデルでの保護効果が報告されている。",
    },
    {
        "id": "doxycycline",
        "name": "ドキシサイクリン (Doxycycline)",
        "query_term": '"doxycycline"[Title/Abstract]',
        "ct_term": "doxycycline",
        "mechanism": "MMP阻害・抗炎症・ミクログリア抑制",
        "approved_use": "テトラサイクリン系抗菌薬（既存承認薬）",
        "caution_flag": False,
        "notes": "低用量抗炎症作用に着目した網膜保護の基礎研究あり。",
    },
    {
        "id": "riluzole",
        "name": "リルゾール (Riluzole)",
        "query_term": '"riluzole"[Title/Abstract]',
        "ct_term": "riluzole",
        "mechanism": "グルタミン酸興奮毒性抑制・神経保護",
        "approved_use": "ALS治療薬（既存承認薬）",
        "caution_flag": False,
        "notes": "網膜内層のリモデリングや二次的神経細胞死を抑える候補として探索対象。",
    },
    {
        "id": "valproic_acid",
        "name": "バルプロ酸 (Valproic acid) ※過去試験で陰性・要注意",
        "query_term": '"valproic acid"[Title/Abstract]',
        "ct_term": "valproic acid",
        "mechanism": "HDAC阻害・抗炎症（かつて有力な転用候補とされた）",
        "approved_use": "抗てんかん薬（既存承認薬）",
        "caution_flag": True,
        "notes": "【重要対照例】大規模RCT（NCT01233609）で有効性が示されず、一部で視野悪化・有害事象も報告。前臨床だけで期待しすぎないための教訓。",
    },
]

# 既知13候補の外側にある「既承認薬・臨床段階化合物」を抄録本文から自動発見するための広域辞書
# (正規表現パターン, 表示名, 既存承認用途/分類)
NOVEL_DRUG_LEXICON: list[tuple[str, str, str]] = [
    (r"\bibuprofen\b", "イブプロフェン (Ibuprofen)", "NSAIDs（抗炎症・解熱鎮痛薬）"),
    (r"\bcelecoxib\b", "セレコキシブ (Celecoxib)", "COX-2阻害薬（抗炎症薬）"),
    (r"\bindomethacin\b", "インドメタシン (Indomethacin)", "NSAIDs（抗炎症薬）"),
    (r"\bdisulfiram\b", "ジスルフィラム (Disulfiram)", "抗酒薬（ALDH阻害・網膜過活動抑制研究）"),
    (r"\bpropranolol\b", "プロプラノロール (Propranolol)", "β遮断薬（降圧薬・不整脈薬）"),
    (r"\bcarvedilol\b", "カルベジロール (Carvedilol)", "αβ遮断薬（心不全・高血圧薬）"),
    (r"\bmetoprolol\b", "メトプロロール (Metoprolol)", "β遮断薬（降圧薬）"),
    (r"\btamsulosin\b", "タムスロシン (Tamsulosin)", "α1遮断薬（前立腺肥大症薬）"),
    (r"\bbromocriptine\b", "ブロモクリプチン (Bromocriptine)", "ドパミン作動薬（パーキンソン病等）"),
    (r"\bvalsartan\b", "バルサルタン (Valsartan)", "ARB（降圧薬）"),
    (r"\blosartan\b", "ロサルタン (Losartan)", "ARB（降圧薬）"),
    (r"\btelmisartan\b", "テルミサルタン (Telmisartan)", "ARB（降圧薬・PPARγ作用）"),
    (r"\bfenofibrate\b", "フェノフィブラート (Fenofibrate)", "脂質異常症薬（PPARα作動薬・糖尿病網膜症実績）"),
    (r"\bpioglitazone\b", "ピオグリタゾン (Pioglitazone)", "糖尿病薬（PPARγ作動薬）"),
    (r"\batorvastatin\b", "アトルバスタチン (Atorvastatin)", "スタチン系（脂質異常症薬）"),
    (r"\brosuvastatin\b", "ロスバスタチン (Rosuvastatin)", "スタチン系（脂質異常症薬）"),
    (r"\bmemantine\b", "メマンチン (Memantine)", "NMDA受容体拮抗薬（アルツハイマー病薬）"),
    (r"\bnilotinib\b", "ニロチニブ (Nilotinib)", "チロシンキナーゼ阻害薬（白血病薬・オートファジー）"),
    (r"\bacetazolamide\b", "アセタゾラミド (Acetazolamide)", "炭酸脱水酵素阻害薬（RPの黄斑浮腫で使用実績）"),
    (r"\bdorzolamide\b", "ドルゾラミド (Dorzolamide)", "点眼炭酸脱水酵素阻害薬（緑内障・黄斑浮腫）"),
    (r"\bbrimonidine\b", "ブリモニジン (Brimonidine)", "α2作動薬点眼（緑内障・神経保護研究）"),
    (r"\bdiltiazem\b", "ジルチアゼム (Diltiazem)", "Ca拮抗薬（降圧・狭心症薬）"),
    (r"\bnilvadipine\b", "ニルバジピン (Nilvadipine)", "Ca拮抗薬（日本でRP進行抑制研究の歴史あり）"),
    (r"\bflunarizine\b", "フルナリジン (Flunarizine)", "Ca拮抗薬（片頭痛薬）"),
    (r"\btamoxifen\b", "タモキシフェン (Tamoxifen)", "SERM（乳がん薬・ミクログリア抑制報告）"),
    (r"\bdeferiprone\b", "デフェリプロン (Deferiprone)", "鉄キレート剤（フェロトーシス抑制研究）"),
    (r"\bdeferoxamine\b", "デフェロキサミン (Deferoxamine)", "鉄キレート剤（フェロトーシス抑制研究）"),
    (r"\bdimethyl fumarate\b", "フマル酸ジメチル (Dimethyl fumarate)", "多発性硬化症薬（Nrf2活性化・抗酸化）"),
    (r"\bfingolimod\b|\bfty720\b", "フィンゴリモド (Fingolimod / FTY720)", "多発性硬化症薬（S1P受容体調節・神経保護）"),
    (r"\bolaparib\b", "オラパリブ (Olaparib)", "PARP阻害薬（視細胞死のPARP経路阻害研究）"),
    (r"\bsildenafil\b|\btadalafil\b", "PDE5阻害薬 (Sildenafil / Tadalafil)", "血流改善薬（網膜血流・cGMP経路※視覚副作用注意）"),
    (r"\blithium\b", "リチウム (Lithium)", "気分安定薬（GSK-3β阻害・神経保護研究）"),
    (r"\bmelatonin\b", "メラトニン (Melatonin)", "睡眠ホルモン・抗酸化（網膜保護基礎研究）"),
    (r"\bsaffron\b|\bcrocin\b", "サフラン / クロシン (Saffron / Crocin)", "天然成分・抗酸化（小規模臨床研究あり）"),
    (r"\bcurcumin\b", "クルクミン (Curcumin)", "抗炎症・抗酸化成分（P23Hモデル研究）"),
    (r"\bresveratrol\b", "レスベラトロール (Resveratrol)", "SIRT1活性化・抗酸化成分"),
    (r"\bquercetin\b", "ケルセチン (Quercetin)", "フラボノイド・抗酸化/抗炎症成分"),
    (r"\bprogesterone\b|\bnorgestrel\b", "プロゲステロン / ノルゲストレル", "ステロイドホルモン（rd10モデル保護報告）"),
    (r"\bdexamethasone\b|\bfluocinolone\b|\btriamcinolone\b", "眼局所ステロイド (Dexamethasone等)", "抗炎症薬（黄斑浮腫・炎症抑制）"),
    (r"\bsemaglutide\b|\bliraglutide\b|\bexendin-4\b", "GLP-1受容体作動薬 (Liraglutide等)", "糖尿病・肥満薬（網膜神経保護研究）"),
]

MODEL_PATTERNS: list[tuple[str, str]] = [
    (r"\brd10\b", "rd10マウス"),
    (r"\brd1\b", "rd1マウス"),
    (r"\bp23h\b", "RHO-P23Hモデル"),
    (r"\brcs\b", "RCSラット"),
    (r"\brd16\b", "rd16マウス"),
    (r"\borganoid", "ヒト網膜オルガノイド"),
    (r"\bpatient|\bclinical trial|\brandomized", "ヒト臨床データ"),
    (r"\blight[- ]induced|\bphotoreceptor degeneration", "光障害/網膜変性モデル"),
]

COMBINATION_PATTERN = re.compile(
    r"\b(combination|combinatorial|synergistic|synergy|co-administration|multi-drug|cocktail)\b",
    flags=re.IGNORECASE,
)


def _pubmed_search(term: str, retmax: int = 5, mindate: str | None = None) -> dict[str, Any]:
    effective_term = term
    if mindate:
        effective_term = f'({term}) AND ("{mindate}/01/01"[PDAT] : "3000/12/31"[PDAT])'
    params: dict[str, Any] = {
        "db": "pubmed",
        "term": effective_term,
        "retmax": retmax,
        "sort": "pub+date",
        "retmode": "json",
    }
    resp = requests.get(PUBMED_ESEARCH, params=params, timeout=25)
    resp.raise_for_status()
    return resp.json().get("esearchresult", {})


def _pubmed_summaries(pmids: list[str]) -> list[dict[str, Any]]:
    if not pmids:
        return []
    params = {
        "db": "pubmed",
        "id": ",".join(pmids),
        "retmode": "json",
    }
    resp = requests.get(PUBMED_ESUMMARY, params=params, timeout=25)
    resp.raise_for_status()
    result = resp.json().get("result", {})
    papers: list[dict[str, Any]] = []
    for pmid in pmids:
        item = result.get(pmid)
        if not item:
            continue
        papers.append(
            {
                "pmid": pmid,
                "title": item.get("title", ""),
                "pubdate": item.get("pubdate", ""),
                "journal": item.get("fulljournalname", item.get("source", "")),
                "url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
            }
        )
    return papers


def _pubmed_fetch_abstracts(pmids: list[str]) -> list[dict[str, Any]]:
    """PubMed efetch XML でタイトル・年・ジャーナル・抄録本文を一括取得する。"""
    if not pmids:
        return []
    params = {
        "db": "pubmed",
        "id": ",".join(pmids),
        "retmode": "xml",
    }
    resp = requests.get(PUBMED_EFETCH, params=params, timeout=30)
    resp.raise_for_status()

    root = ET.fromstring(resp.text)
    articles: list[dict[str, Any]] = []
    for art in root.findall(".//PubmedArticle"):
        pmid = (art.findtext(".//MedlineCitation/PMID") or "").strip()
        title_el = art.find(".//Article/ArticleTitle")
        title = "".join(title_el.itertext()).strip() if title_el is not None else ""
        journal = (art.findtext(".//Article/Journal/Title") or "").strip()
        year = (
            art.findtext(".//Article/Journal/JournalIssue/PubDate/Year")
            or art.findtext(".//Article/Journal/JournalIssue/PubDate/MedlineDate")
            or ""
        ).strip()
        abstract_parts = [
            "".join(el.itertext()).strip()
            for el in art.findall(".//Article/Abstract/AbstractText")
        ]
        abstract = " ".join(p for p in abstract_parts if p)
        articles.append(
            {
                "pmid": pmid,
                "title": title,
                "pubdate": year[:4] if year else "",
                "journal": journal,
                "abstract": abstract,
                "url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
            }
        )
    return articles


def mine_novel_candidates_from_abstracts(
    articles: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """抄録本文から既知リスト外の既存薬候補・動物モデル・併用療法を自動抽出する。"""
    hits_by_drug: dict[str, dict[str, Any]] = {}

    for art in articles:
        combined_text = f"{art.get('title', '')} {art.get('abstract', '')}"
        if not combined_text.strip():
            continue

        models_found = [
            label
            for pat, label in MODEL_PATTERNS
            if re.search(pat, combined_text, flags=re.IGNORECASE)
        ]
        is_combo = bool(COMBINATION_PATTERN.search(combined_text))

        for pat, drug_name, approved_use in NOVEL_DRUG_LEXICON:
            if re.search(pat, combined_text, flags=re.IGNORECASE):
                entry = hits_by_drug.setdefault(
                    drug_name,
                    {
                        "drug_name": drug_name,
                        "approved_use": approved_use,
                        "mention_count": 0,
                        "combination_mentions": 0,
                        "models": set(),
                        "papers": [],
                    },
                )
                entry["mention_count"] += 1
                if is_combo:
                    entry["combination_mentions"] += 1
                entry["models"].update(models_found)
                entry["papers"].append(
                    {
                        "pmid": art["pmid"],
                        "pubdate": art["pubdate"],
                        "title": art["title"],
                        "journal": art["journal"],
                        "url": art["url"],
                        "is_combination": is_combo,
                        "snippet": (art.get("abstract", "")[:220] + "...")
                        if len(art.get("abstract", "")) > 220
                        else art.get("abstract", ""),
                    }
                )

    results: list[dict[str, Any]] = []
    for entry in hits_by_drug.values():
        results.append(
            {
                "drug_name": entry["drug_name"],
                "approved_use": entry["approved_use"],
                "mention_count": entry["mention_count"],
                "combination_mentions": entry["combination_mentions"],
                "models": sorted(entry["models"]),
                "papers": entry["papers"][:3],
            }
        )

    results.sort(
        key=lambda x: (
            -x["mention_count"],
            -x["combination_mentions"],
            x["drug_name"],
        )
    )
    return results


def _ct_gov_drug_trials(drug_term: str) -> dict[str, Any]:
    params = {
        "query.cond": "Retinitis Pigmentosa",
        "query.intr": drug_term,
        "pageSize": 20,
        "format": "json",
    }
    resp = requests.get(CT_GOV_URL, params=params, timeout=25)
    resp.raise_for_status()
    studies = resp.json().get("studies", [])
    records = []
    for s in studies:
        ps = s.get("protocolSection", {})
        ident = ps.get("identificationModule", {})
        status = ps.get("statusModule", {}).get("overallStatus", "")
        phases = ps.get("designModule", {}).get("phases", [])
        records.append(
            {
                "nct_id": ident.get("nctId", ""),
                "title": ident.get("briefTitle", ""),
                "status": status,
                "phase": ", ".join(phases) if phases else "N/A",
                "url": f"https://clinicaltrials.gov/study/{ident.get('nctId', '')}",
            }
        )
    return {"total": len(records), "trials": records}


def classify_evidence_tier(
    caution_flag: bool,
    ct_total: int,
    active_trials: int,
    pubmed_total: int,
    pubmed_recent: int,
) -> tuple[str, int]:
    """エビデンス段階とソート用優先スコア（高いほど上位）を返す。"""
    if caution_flag:
        return ("過去試験で陰性・要注意（対照例）", -100)
    if active_trials > 0:
        return ("臨床試験進行中（最注目）", 100 + active_trials * 10 + pubmed_recent)
    if ct_total > 0:
        return ("臨床試験実績あり", 60 + ct_total * 5 + pubmed_recent)
    if pubmed_total >= 5 and pubmed_recent >= 2:
        return ("前臨床エビデンス豊富（転用検討候補）", 40 + pubmed_recent * 2)
    if pubmed_total >= 1:
        return ("基礎・探索段階", 10 + pubmed_total)
    return ("RPでの直接報告少（仮説段階）", 0)


def scout_candidates(offline: bool = False) -> dict[str, Any]:
    """全候補薬のスクリーニングと、抄録マイニングによる新規候補発見を実行する。"""
    RAW_DIR.mkdir(parents=True, exist_ok=True)

    if offline:
        cached = sorted(RAW_DIR.glob("scout_*.json"))
        if not cached:
            raise FileNotFoundError(
                "オフラインモード用のキャッシュが見つかりません。先にオンラインで実行してください。"
            )
        return json.loads(cached[-1].read_text(encoding="utf-8"))

    evaluated: list[dict[str, Any]] = []

    for drug in CANDIDATE_DRUGS:
        base_query = f'("retinitis pigmentosa"[Title/Abstract]) AND ({drug["query_term"]})'
        total_res = _pubmed_search(base_query, retmax=3)
        time.sleep(0.38)
        recent_res = _pubmed_search(base_query, retmax=3, mindate="2021")
        time.sleep(0.38)

        total_count = int(total_res.get("count", 0))
        recent_count = int(recent_res.get("count", 0))
        top_pmids = recent_res.get("idlist", []) or total_res.get("idlist", [])
        papers = _pubmed_summaries(top_pmids[:3])
        time.sleep(0.38)

        ct_info = _ct_gov_drug_trials(drug["ct_term"])
        time.sleep(0.25)

        active_statuses = {
            "RECRUITING",
            "NOT_YET_RECRUITING",
            "ACTIVE_NOT_RECRUITING",
            "ENROLLING_BY_INVITATION",
        }
        active_count = sum(1 for t in ct_info["trials"] if t["status"] in active_statuses)

        tier, score = classify_evidence_tier(
            caution_flag=drug["caution_flag"],
            ct_total=ct_info["total"],
            active_trials=active_count,
            pubmed_total=total_count,
            pubmed_recent=recent_count,
        )

        evaluated.append(
            {
                "id": drug["id"],
                "name": drug["name"],
                "mechanism": drug["mechanism"],
                "approved_use": drug["approved_use"],
                "caution_flag": drug["caution_flag"],
                "notes": drug["notes"],
                "pubmed_total": total_count,
                "pubmed_recent_2021_plus": recent_count,
                "latest_papers": papers,
                "ct_total": ct_info["total"],
                "ct_active": active_count,
                "ct_trials": ct_info["trials"][:5],
                "evidence_tier": tier,
                "priority_score": score,
            }
        )

    evaluated.sort(key=lambda x: (-x["priority_score"], -x["pubmed_recent_2021_plus"]))

    # オープン探索＋抄録マイニング：直近のRP×転用/神経保護/既存薬論文を最大40件取得して自動解析
    discovery_query = (
        '("retinitis pigmentosa"[Title/Abstract]) AND '
        '("drug repurposing"[Title/Abstract] OR "drug repositioning"[Title/Abstract] '
        'OR "repurposed"[Title/Abstract] OR "repositioned"[Title/Abstract] '
        'OR ("neuroprotection"[Title/Abstract] AND ("drug"[Title/Abstract] OR "FDA"[Title/Abstract] OR "approved"[Title/Abstract] OR "pharmacological"[Title/Abstract])) '
        'OR ("photoreceptor"[Title/Abstract] AND "combination"[Title/Abstract] AND "therapy"[Title/Abstract]))'
    )
    disc_res = _pubmed_search(discovery_query, retmax=40, mindate="2020")
    time.sleep(0.4)
    disc_pmids = disc_res.get("idlist", [])[:40]
    disc_articles = _pubmed_fetch_abstracts(disc_pmids)
    novel_hits = mine_novel_candidates_from_abstracts(disc_articles)

    result = {
        "fetched_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "candidates": evaluated,
        "discovery_papers_total": int(disc_res.get("count", 0)),
        "discovery_scanned_count": len(disc_articles),
        "novel_repurposing_hits": novel_hits,
        "discovery_papers": [
            {
                "pmid": a["pmid"],
                "title": a["title"],
                "pubdate": a["pubdate"],
                "journal": a["journal"],
                "url": a["url"],
            }
            for a in disc_articles[:20]
        ],
    }

    cache_path = RAW_DIR / f"scout_{datetime.now().strftime('%Y%m%d')}.json"
    cache_path.write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return result


def _tier_badge(tier: str, caution: bool) -> str:
    if caution:
        return f'<span class="badge badge-warn">{html.escape(tier)}</span>'
    if "進行中" in tier:
        return f'<span class="badge badge-active">{html.escape(tier)}</span>'
    if "実績あり" in tier:
        return f'<span class="badge badge-clinical">{html.escape(tier)}</span>'
    if "豊富" in tier:
        return f'<span class="badge badge-preclin">{html.escape(tier)}</span>'
    return f'<span class="badge badge-neutral">{html.escape(tier)}</span>'


def render_html(data: dict[str, Any]) -> str:
    rows = []
    for c in data["candidates"]:
        papers_html = "<br>".join(
            f'<a href="{html.escape(p["url"])}" target="_blank" rel="noopener">[{html.escape(p["pubdate"][:4])}] {html.escape(p["title"][:95])}</a>'
            for p in c["latest_papers"][:2]
        ) or '<span class="muted">該当論文なし</span>'

        trials_html = "<br>".join(
            f'<a href="{html.escape(t["url"])}" target="_blank" rel="noopener">{html.escape(t["nct_id"])}</a> ({html.escape(t["phase"])} / {html.escape(t["status"])})'
            for t in c["ct_trials"][:3]
        ) or '<span class="muted">RP対象試験なし</span>'

        rows.append(
            f"""
            <tr>
              <td>
                <strong>{html.escape(c['name'])}</strong><br>
                {_tier_badge(c['evidence_tier'], c['caution_flag'])}<br>
                <span class="sub">{html.escape(c['approved_use'])}</span>
              </td>
              <td>
                {html.escape(c['mechanism'])}<br>
                <span class="sub">{html.escape(c['notes'])}</span>
              </td>
              <td>
                全期間: <strong>{c['pubmed_total']}</strong>件<br>
                2021年以降: <strong>{c['pubmed_recent_2021_plus']}</strong>件
              </td>
              <td>{trials_html}</td>
              <td class="papers">{papers_html}</td>
            </tr>
            """
        )

    novel_rows = []
    for h in data.get("novel_repurposing_hits", []):
        combo_badge = (
            '<span class="badge badge-combo">併用療法の言及あり</span> '
            if h["combination_mentions"] > 0
            else ""
        )
        models_txt = ", ".join(h["models"]) if h["models"] else "抄録内に明示なし"
        paper_links = "<br>".join(
            f'<a href="{html.escape(p["url"])}" target="_blank" rel="noopener">[{html.escape(p["pubdate"])}] {html.escape(p["title"][:95])}</a>'
            for p in h["papers"][:2]
        )
        novel_rows.append(
            f"""
            <tr>
              <td>
                <strong>{html.escape(h['drug_name'])}</strong><br>
                {combo_badge}<span class="sub">{html.escape(h['approved_use'])}</span>
              </td>
              <td><strong>{h['mention_count']}</strong>件</td>
              <td>{html.escape(models_txt)}</td>
              <td class="papers">{paper_links}</td>
            </tr>
            """
        )

    disc_items = []
    for p in data["discovery_papers"]:
        disc_items.append(
            f"""
            <li>
              <strong>[{html.escape(p['pubdate'])}]</strong>
              <a href="{html.escape(p['url'])}" target="_blank" rel="noopener">{html.escape(p['title'])}</a>
              <span class="sub"> — {html.escape(p['journal'])} (PMID: {html.escape(p['pmid'])})</span>
            </li>
            """
        )

    return f"""<!DOCTYPE html>
<html lang="ja">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>RP 既存承認薬転用（ドラッグ・リポジショニング）探索レポート</title>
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
    .container {{ max-width: 1200px; margin: 0 auto; padding: 28px 20px 64px; }}
    header {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-left: 6px solid #0f766e;
      border-radius: 10px;
      padding: 22px 24px;
      margin-bottom: 20px;
    }}
    h1 {{ margin: 0 0 8px; font-size: 1.55rem; }}
    h2 {{ margin: 28px 0 12px; font-size: 1.25rem; border-bottom: 2px solid var(--border); padding-bottom: 6px; }}
    .meta {{ color: var(--muted); font-size: 0.92rem; margin: 4px 0; }}
    .danger-box {{
      background: #fef2f2;
      border: 1px solid #b91c1c;
      color: #7f1d1d;
      border-radius: 8px;
      padding: 14px 18px;
      margin: 16px 0 24px;
      font-size: 0.94rem;
    }}
    .info-box {{
      background: #eff6ff;
      border: 1px solid #1d4ed8;
      color: #1e3a8a;
      border-radius: 8px;
      padding: 14px 18px;
      margin: 16px 0 24px;
      font-size: 0.94rem;
    }}
    .table-wrap {{
      overflow-x: auto;
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 10px;
    }}
    table {{ width: 100%; border-collapse: collapse; font-size: 0.9rem; }}
    th, td {{ padding: 11px 12px; border-bottom: 1px solid var(--border); text-align: left; vertical-align: top; }}
    th {{ background: #f1f5f9; font-weight: 700; white-space: nowrap; }}
    tr:last-child td {{ border-bottom: none; }}
    a {{ color: var(--accent); text-decoration: underline; }}
    .sub {{ color: var(--muted); font-size: 0.83rem; }}
    .muted {{ color: var(--muted); }}
    .papers {{ min-width: 260px; }}
    .badge {{
      display: inline-block;
      padding: 2px 8px;
      border-radius: 999px;
      font-size: 0.76rem;
      font-weight: 700;
      margin: 4px 0;
    }}
    .badge-active {{ background: #166534; color: #ffffff; }}
    .badge-clinical {{ background: #1d4ed8; color: #ffffff; }}
    .badge-preclin {{ background: #0f766e; color: #ffffff; }}
    .badge-combo {{ background: #6b21a8; color: #ffffff; }}
    .badge-neutral {{ background: #475569; color: #ffffff; }}
    .badge-warn {{ background: #991b1b; color: #ffffff; }}
    ul.paper-list {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 18px 24px 18px 36px;
    }}
    ul.paper-list li {{ margin-bottom: 10px; }}
  </style>
</head>
<body>
  <div class="container">
    <header>
      <h1>RP 既存承認薬転用（ドラッグ・リポジショニング）探索レポート</h1>
      <p class="meta">データ取得日時: {html.escape(data['fetched_at'])} / 抄録スキャン対象: 直近{data.get('discovery_scanned_count', 0)}論文 / 一次ソース: PubMed &amp; ClinicalTrials.gov</p>
    </header>

    <div class="danger-box">
      <strong>医療安全上の重要な注意：</strong>このレポートは「5〜10年以内に医師主導治験等へ進みうる研究候補」を一次論文から整理する研究探索ツールです。<strong>記載された薬剤・成分を自己判断で服用しないでください。</strong>（たとえばバルプロ酸のように、動物実験で有望に見えてもヒトの臨床試験で有効性が否定されたり悪化リスクが報告された例があります。）
    </div>

    <div class="info-box">
      <strong>なぜ「既存承認薬の転用」をAIで追うのか：</strong>ゼロからの新薬開発は10〜15年かかりますが、ヒトでの安全性が確認済みの既存薬（例：SENTANのピタバスタチン、NAC AttackのN-アセチルシステイン）であれば、医師主導治験（jRCT）などを通じて数年単位で臨床検証に進める可能性があります。
    </div>

    <section>
      <h2>✨ 抄録マイニングで自動発見された「未追跡の既存薬・併用候補」（{len(data.get('novel_repurposing_hits', []))}候補）</h2>
      <p class="sub">2020年以降のRPドラッグ・リポジショニング／神経保護／併用療法の最新論文{data.get('discovery_scanned_count', 0)}件の抄録本文から、既知13候補以外の既存承認薬・保護成分を自動抽出しました。</p>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>自動抽出された候補薬・既承認用途</th>
              <th>抄録言及数</th>
              <th>確認されたモデル・対象</th>
              <th>根拠論文 (PubMed)</th>
            </tr>
          </thead>
          <tbody>
            {''.join(novel_rows) or '<tr><td colspan="4" class="muted">今回のスキャンでは未追跡の既存薬ヒットはありませんでした。</td></tr>'}
          </tbody>
        </table>
      </div>
    </section>

    <section>
      <h2>📊 主要な既知13候補のエビデンス横断比較</h2>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>候補薬 / エビデンス段階</th>
              <th>作用機序・位置づけ</th>
              <th>PubMed論文数</th>
              <th>RP臨床試験 (CT.gov)</th>
              <th>直近の主要論文 (PubMed)</th>
            </tr>
          </thead>
          <tbody>
            {''.join(rows)}
          </tbody>
        </table>
      </div>
    </section>

    <section>
      <h2>🔎 抄録スキャン対象となった2020年以降の関連論文（上位{len(data['discovery_papers'])}件 / 全{data['discovery_papers_total']}件）</h2>
      <ul class="paper-list">
        {''.join(disc_items) or '<li>該当論文が見つかりませんでした。</li>'}
      </ul>
    </section>
  </div>
</body>
</html>
"""


def run(offline: bool = False) -> dict[str, Any]:
    data = scout_candidates(offline=offline)
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    json_path = RESULTS_DIR / "repurposing_candidates.json"
    html_path = RESULTS_DIR / "repurposing_candidates.html"

    json_path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    html_path.write_text(render_html(data), encoding="utf-8")
    return data


def main() -> None:
    parser = argparse.ArgumentParser(
        description="RP既存承認薬転用（ドラッグ・リポジショニング）探索パイプライン"
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="最新のローカルキャッシュからオフライン実行する",
    )
    args = parser.parse_args()

    data = run(offline=args.offline)
    novel_hits = data.get("novel_repurposing_hits", [])
    print(
        f"完了: 既知{len(data['candidates'])}候補を評価 / 抄録{data.get('discovery_scanned_count', 0)}件から未追跡候補 {len(novel_hits)}件を自動発見"
    )
    for h in novel_hits[:5]:
        print(
            f"  [新規発見] {h['drug_name']} (言及{h['mention_count']}件 / モデル: {', '.join(h['models']) or '不明'})"
        )
    print("出力:")
    print(f"  - {RESULTS_DIR / 'repurposing_candidates.json'}")
    print(f"  - {RESULTS_DIR / 'repurposing_candidates.html'}")


if __name__ == "__main__":
    main()
