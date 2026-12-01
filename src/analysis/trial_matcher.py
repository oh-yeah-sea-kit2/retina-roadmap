#!/usr/bin/env python3
"""
パーソナル治験・治療マッチング＆国内優先トラッカー

ClinicalTrials.gov API v2 とローカル知識ベース (clinical_programs.json) を統合し、
指定した遺伝子型（未確定なら "unknown"）に合致する治験・プログラムを抽出して
JSON および WCAG AA 準拠の HTML レポートを生成する。

実行例:
  # 遺伝子型がまだ分からない段階（型不問＋国内試験を優先表示）
  uv run --with requests python src/analysis/trial_matcher.py --gene unknown

  # 遺伝子型が判明した後（例: EYS, USH2A, RPGR, RHO）
  uv run --with requests python src/analysis/trial_matcher.py --gene EYS
"""

from __future__ import annotations

import argparse
import html
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

import requests

CT_GOV_URL = "https://clinicaltrials.gov/api/v2/studies"
RAW_DIR = Path("data/raw/clinical_trials")
KB_PATH = Path("data/knowledge_base/clinical_programs.json")
RESULTS_DIR = Path("results")

ACTIVE_STATUSES = [
    "RECRUITING",
    "NOT_YET_RECRUITING",
    "ACTIVE_NOT_RECRUITING",
    "ENROLLING_BY_INVITATION",
    "AVAILABLE",
]

# RPの主要な原因遺伝子（誤検知を避けるため単語境界でマッチ）
KNOWN_RP_GENES = [
    "RPGR",
    "USH2A",
    "RHO",
    "EYS",
    "RPE65",
    "PDE6A",
    "PDE6B",
    "PRPF31",
    "NR2E3",
    "ABCA4",
    "CEP290",
    "CNGB1",
    "CNGA1",
    "RP1",
    "RP2",
    "MERTK",
    "CRB1",
    "RLBP1",
    "MAK",
    "PROM1",
    "PRPH2",
    "CERKL",
    "FAM161A",
    "IMPG2",
    "SNRNP200",
    "PRPF8",
    "RPGRIP1",
    "GUCY2D",
    "CHM",
    "MYO7A",
    "CLRN1",
    "BBS1",
    "BBS10",
    "AIPL1",
    "TULP1",
]

# 型不問（gene-agnostic）を強く示唆する表現
AGNOSTIC_KEYWORDS = [
    "gene-agnostic",
    "gene agnostic",
    "mutation-agnostic",
    "mutation agnostic",
    "mutation-independent",
    "mutation independent",
    "regardless of gene",
    "regardless of genetic",
    "optogenetic",
    "mco-010",
    "mogenry",
    "ocu400",
    "spvn06",
    "rdcvf",
    "n-acetylcysteine",
    "npi-001",
    "pitavastatin",
    "jcell",
    "retinal sheet",
    "dsp-3077",
    "rv-001",
    "prosthesis",
    "retinal implant",
]

# B軸（視覚再建・再生）を示唆する表現
VISION_RESTORATION_KEYWORDS = [
    "optogenetic",
    "mco-010",
    "mogenry",
    "rv-001",
    "gs030",
    "spvn20",
    "rtx-015",
    "stem cell",
    "ips",
    "retinal sheet",
    "dsp-3077",
    "jcell",
    "opct-001",
    "photoreceptor transplant",
    "cell therapy",
    "cell replacement",
    "prosthesis",
    "retinal implant",
    "bionic",
    "visual restoration",
]

# A軸（進行抑制・網膜保護）を示唆する表現
SLOW_PROGRESSION_KEYWORDS = [
    "n-acetylcysteine",
    "nac ",
    "npi-001",
    "naca",
    "pitavastatin",
    "statin",
    "ocu400",
    "spvn06",
    "rdcvf",
    "neuroprotect",
    "oxidative",
    "cone preservation",
    "slow progression",
    "gene therapy",
    "aav",
    "antisense",
    "ultevursen",
    "vp-001",
    "agtc-501",
    "laru-zova",
    "bota-vec",
    "botaretigene",
    "crispr",
    "editing",
    "vitamin",
    "tudca",
    "udca",
    "metformin",
    "minocycline",
    "valproic",
    "nicotinamide",
]

# 既存薬転用・低分子/サプリ系を示唆する表現
REPURPOSING_KEYWORDS = [
    "n-acetylcysteine",
    "pitavastatin",
    "statin",
    "metformin",
    "valproic",
    "minocycline",
    "doxycycline",
    "tudca",
    "ursodeoxycholic",
    "nicotinamide",
    "vitamin",
    "edaravone",
    "rapamycin",
    "sirolimus",
    "riluzole",
    "memantine",
    "lutein",
    "dha",
    "omega-3",
    "curcumin",
    "saffron",
    "acetazolamide",
    "dorzolamide",
    "brimonidine",
]


# 米国・欧州の世界トップクラス網膜遺伝性疾患（IRD）専門センター
# (検索用キーワードリスト, 表示名, 国/地域, 国際患者窓口の参考URL)
TOP_GLOBAL_CENTERS: list[tuple[list[str], str, str, str]] = [
    (["bascom palmer"], "Bascom Palmer Eye Institute (Miami, US)", "US", "https://umiamihealth.org/bascom-palmer-eye-institute/patient-care/international-patients"),
    (["mass eye and ear", "massachusetts eye and ear"], "Mass Eye and Ear / Harvard (Boston, US)", "US", "https://masseyeandear.org/patients/international"),
    (["wilmer eye", "johns hopkins"], "Wilmer Eye Institute / Johns Hopkins (Baltimore, US)", "US", "https://www.hopkinsmedicine.org/international"),
    (["scheie eye", "university of pennsylvania", "wills eye"], "UPenn Scheie / Wills Eye (Philadelphia, US)", "US", "https://www.pennmedicine.org/for-patients-and-visitors/for-international-patients"),
    (["casey eye", "oregon health"], "Casey Eye Institute / OHSU (Portland, US)", "US", "https://www.ohsu.edu/casey-eye-institute"),
    (["kellogg eye", "university of michigan"], "Kellogg Eye Center / U-Mich (Ann Arbor, US)", "US", "https://www.umkelloggeye.org/"),
    (["harkness eye", "columbia university"], "Columbia / Harkness Eye Institute (New York, US)", "US", "https://www.vagelos.columbia.edu/departments-centers/ophthalmology"),
    (["byers eye", "stanford"], "Byers Eye Institute / Stanford (Palo Alto, US)", "US", "https://stanfordhealthcare.org/for-patients-visitors/international-services.html"),
    (["retina foundation of the southwest"], "Retina Foundation of the Southwest (Dallas, US)", "US", "https://retinafoundation.org/"),
    (["national eye institute", "national institutes of health"], "National Eye Institute / NIH (Bethesda, US)", "US", "https://www.nei.nih.gov/"),
    (["moorfields"], "Moorfields Eye Hospital (London, UK)", "EU/UK", "https://www.moorfields.nhs.uk/private"),
    (["oxford eye", "university of oxford", "john radcliffe"], "Oxford Eye Hospital (Oxford, UK)", "EU/UK", "https://www.ouh.nhs.uk/"),
    (["quinze-vingts", "institut de la vision", "15-20"], "Quinze-Vingts / Institut de la Vision (Paris, FR)", "EU/UK", "https://www.15-20.fr/"),
    (["tübingen", "tubingen"], "University Eye Hospital Tübingen (DE)", "EU/UK", "https://www.medizin.uni-tuebingen.de/"),
    (["radboud"], "Radboud University Medical Center (Nijmegen, NL)", "EU/UK", "https://www.radboudumc.nl/"),
    (["ghent university"], "Ghent University Hospital (Ghent, BE)", "EU/UK", "https://www.uzgent.be/"),
]

US_COUNTRIES = {"United States"}
EU_UK_COUNTRIES = {
    "United Kingdom",
    "France",
    "Germany",
    "Netherlands",
    "Belgium",
    "Italy",
    "Spain",
    "Switzerland",
    "Sweden",
    "Denmark",
    "Austria",
    "Ireland",
    "Finland",
    "Norway",
    "Poland",
    "Portugal",
}


def detect_top_global_centers(locations: list[dict[str, Any]]) -> list[str]:
    """試験の実施施設リストから米欧の主要眼科センターを検出する。"""
    matched_centers: list[str] = []
    for loc in locations:
        fac = f"{loc.get('facility', '')} {loc.get('city', '')}".lower()
        for keywords, display_name, _region, _url in TOP_GLOBAL_CENTERS:
            if any(kw in fac for kw in keywords):
                if display_name not in matched_centers:
                    matched_centers.append(display_name)
    return matched_centers


def build_english_inquiry_template(
    gene: str,
    top_center_trials: list[dict[str, Any]],
) -> str:
    """海外主要眼科センター（International Patient Services / 治験窓口）向けの英語問い合わせ雛形を生成する。"""
    gene_upper = gene.strip().upper()
    is_unknown = gene_upper in ("", "UNKNOWN", "未確定", "不明")
    gene_line = (
        "Genetic Testing Status: Scheduled / in progress in Japan (currently seeking gene-agnostic options and international evaluation)"
        if is_unknown
        else f"Confirmed Causative Gene: {gene_upper} (English genetic test report available upon request)"
    )

    sample_ncts = ", ".join(t["nct_id"] for t in top_center_trials[:5]) or "[Insert NCT number(s) of interest]"

    return f"""====================================================================
ENGLISH INQUIRY & MEDICAL SUMMARY TEMPLATE FOR OVERSEAS EYE CENTERS
(For International Patient Services / Inherited Retinal Disease Clinic)
====================================================================

[Subject Line]
International Self-Pay Patient Inquiry: Retinitis Pigmentosa (RP) — Consultation / Clinical Trial & Approved Therapy Evaluation

[Email Body]
Dear International Patient Services / Inherited Retinal Disease (IRD) Team,

My name is [Your Full Name], a [Age]-year-old patient from Japan diagnosed with Retinitis Pigmentosa (RP).
I am writing to inquire about scheduling an international consultation (self-pay) to evaluate my eligibility for:
  1. Currently approved or upcoming gene/optogenetic/pharmacological therapies, and/or
  2. Active clinical trials conducted at your institution (e.g., {sample_ncts}).

I am prepared to travel internationally and cover medical/travel expenses as a self-pay patient if I meet the medical eligibility criteria.

--- Patient Clinical Summary ---
- Diagnosis: Retinitis Pigmentosa (diagnosed in [Year])
- {gene_line}
- Family History: [None / Autosomal dominant / Autosomal recessive / X-linked / Unknown]
- Current Visual Acuity (BCVA): Right Eye [e.g., 20/40 (0.5)], Left Eye [e.g., 20/40 (0.5)]
- Visual Field: [e.g., Goldmann / Humphrey — central ~XX degrees remaining]
- Macular OCT (Ellipsoid Zone width / Cystoid Macular Edema): [Available / CME present or absent]
- Full-field ERG: [Severely reduced / Non-recordable / Date]
- Current Medications & Ocular History: [None / Cataract surgery / etc.]

--- Available Medical Records (Ready to Share in English / DICOM / PDF) ---
[ ] Genetic testing report (panel / WES) with variant nomenclature (HGVS)
[ ] Recent macular OCT scans (images + thickness / EZ width)
[ ] Visual field test results (Humphrey / Goldmann)
[ ] Fundus photographs & Fundus Autofluorescence (FAF)
[ ] Referral summary from my ophthalmologist in Japan

--- Questions ---
1. Could you advise on the process and requirements to initiate an International Patient medical record review or second opinion with your IRD specialist team?
2. Based on my profile, are there any active trials or upcoming approved therapies (including gene-agnostic neuroprotective or optogenetic approaches) for which I should be screened?
3. Could you provide an estimated cost range for an initial international evaluation (and, if applicable, self-pay treatment pathways)?

Thank you very much for your time and assistance. I look forward to your guidance on the next steps.

Sincerely,
[Your Full Name]
Location: Japan (Time Zone: JST / UTC+9)
Email: [Your Email]
Phone: [+81-XX-XXXX-XXXX]
"""


def fetch_bci_visual_trials(offline: bool = False) -> list[dict[str, Any]]:
    """Neuralink Blindsight等の脳インプラント視覚再建試験がClinicalTrials.govに登録されていないか監視する。"""
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    cache_path = RAW_DIR / "bci_visual_latest.json"

    if offline:
        if cache_path.exists():
            return json.loads(cache_path.read_text(encoding="utf-8"))
        return []

    params = {
        "query.spons": "Neuralink",
        "query.term": "Blindsight OR blindness OR vision OR visual",
        "pageSize": 20,
        "format": "json",
    }
    try:
        resp = requests.get(CT_GOV_URL, params=params, timeout=20)
        resp.raise_for_status()
        studies = resp.json().get("studies", [])
    except requests.RequestException:
        return json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else []

    parsed = [parse_study(s) for s in studies]
    # 運動機能チップ(LINK/N1)の誤混入を防ぎ、視覚系キーワードを含む試験のみ抽出
    visual_kw = ("blindsight", "blind", "vision", "visual", "retina", "optic")
    visual_only = [
        t
        for t in parsed
        if any(kw in (t["title"] + " " + " ".join(t["interventions"])).lower() for kw in visual_kw)
    ]
    cache_path.write_text(
        json.dumps(visual_only, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return visual_only


def fetch_active_rp_trials(offline: bool = False) -> dict[str, Any]:
    """ClinicalTrials.gov API v2 から活動中・募集中のRP試験を取得（またはキャッシュ読込）。"""
    RAW_DIR.mkdir(parents=True, exist_ok=True)

    if offline:
        cached = sorted(RAW_DIR.glob("matcher_*.json"))
        if not cached:
            raise FileNotFoundError(
                "オフラインモード用のキャッシュが見つかりません。先にオンラインで実行してください。"
            )
        return json.loads(cached[-1].read_text(encoding="utf-8"))

    params = {
        "query.cond": "Retinitis Pigmentosa",
        "filter.overallStatus": ",".join(ACTIVE_STATUSES),
        "pageSize": 200,
        "format": "json",
    }

    studies: list[dict[str, Any]] = []
    next_page_token: str | None = None

    while True:
        req_params = dict(params)
        if next_page_token:
            req_params["pageToken"] = next_page_token
        resp = requests.get(CT_GOV_URL, params=req_params, timeout=30)
        resp.raise_for_status()
        payload = resp.json()
        studies.extend(payload.get("studies", []))
        next_page_token = payload.get("nextPageToken")
        if not next_page_token or len(studies) >= 600:
            break

    result = {
        "fetched_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "total_studies": len(studies),
        "studies": studies,
    }
    cache_path = RAW_DIR / f"matcher_{datetime.now().strftime('%Y%m%d')}.json"
    cache_path.write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return result


def detect_target_genes(text: str) -> list[str]:
    """テキストからRP関連の原因遺伝子名を抽出する。"""
    found: list[str] = []
    for gene in KNOWN_RP_GENES:
        # 短い遺伝子名(RHO, EYS, RP1, RP2, MAK, CHM)は大文字一致を優先して誤検知を防ぐ
        if len(gene) <= 3:
            pattern = rf"\b{re.escape(gene)}\b"
            if re.search(pattern, text):
                found.append(gene)
        else:
            pattern = rf"\b{re.escape(gene)}\b"
            if re.search(pattern, text, flags=re.IGNORECASE):
                found.append(gene)
    return found


def classify_axis(text: str, study_type: str) -> str:
    """試験の目的軸を分類する。"""
    if study_type != "INTERVENTIONAL":
        return "観察・自然歴研究"
    lower = text.lower()
    if any(kw in lower for kw in VISION_RESTORATION_KEYWORDS):
        return "B軸（視覚再建・再生）"
    if any(kw in lower for kw in SLOW_PROGRESSION_KEYWORDS):
        return "A軸（進行抑制・保護）"
    return "その他介入（デバイス・リハビリ等）"


def is_repurposing_trial(text: str, intervention_types: list[str]) -> bool:
    """既存薬転用・低分子/サプリ系の試験かどうかを判定する。"""
    lower = text.lower()
    if any(kw in lower for kw in REPURPOSING_KEYWORDS):
        return True
    if "DIETARY_SUPPLEMENT" in intervention_types:
        return True
    return False


def parse_study(study: dict[str, Any]) -> dict[str, Any]:
    """ClinicalTrials.gov の1件の study を構造化レコードへ変換する。"""
    ps = study.get("protocolSection", {})
    ident = ps.get("identificationModule", {})
    status_mod = ps.get("statusModule", {})
    design = ps.get("designModule", {})
    sponsor = ps.get("sponsorCollaboratorsModule", {})
    arms = ps.get("armsInterventionsModule", {})
    elig = ps.get("eligibilityModule", {})
    contacts = ps.get("contactsLocationsModule", {})

    nct_id = ident.get("nctId", "")
    brief_title = ident.get("briefTitle", "")
    official_title = ident.get("officialTitle", "")
    overall_status = status_mod.get("overallStatus", "")
    last_update = status_mod.get("lastUpdatePostDateStruct", {}).get("date", "")
    primary_completion = status_mod.get("primaryCompletionDateStruct", {}).get(
        "date", ""
    )

    study_type = design.get("studyType", "")
    phases = design.get("phases", [])
    phase_str = ", ".join(phases) if phases else ("OBSERVATIONAL" if study_type != "INTERVENTIONAL" else "N/A")

    lead_sponsor = sponsor.get("leadSponsor", {}).get("name", "")

    interventions = arms.get("interventions", [])
    intervention_names = [i.get("name", "") for i in interventions if i.get("name")]
    intervention_types = [i.get("type", "") for i in interventions if i.get("type")]

    elig_text = elig.get("eligibilityCriteria", "")
    min_age = elig.get("minimumAge", "")
    max_age = elig.get("maximumAge", "")

    locations = contacts.get("locations", [])
    countries = sorted({loc.get("country", "") for loc in locations if loc.get("country")})
    japan_sites = [
        f"{loc.get('facility', '施設名未記載')} ({loc.get('city', '')})"
        for loc in locations
        if loc.get("country") == "Japan"
    ]
    top_global_centers = detect_top_global_centers(locations)
    in_us = any(c in US_COUNTRIES for c in countries)
    in_eu = any(c in EU_UK_COUNTRIES for c in countries)

    central_contacts = contacts.get("centralContacts", [])
    contact_emails = [
        c.get("email", "") for c in central_contacts if c.get("email")
    ]
    contact_names = [
        c.get("name", "") for c in central_contacts if c.get("name")
    ]

    # タイトル・介入名でまず遺伝子特異性を判定（適格基準のみに除外条件として出る遺伝子による誤分類を抑える）
    primary_text = " ".join([brief_title, official_title, " ".join(intervention_names)])
    full_text = " ".join([primary_text, elig_text[:1500]])

    genes_in_title = detect_target_genes(primary_text)
    lower_primary = primary_text.lower()
    explicit_agnostic = any(kw in lower_primary for kw in AGNOSTIC_KEYWORDS)

    if genes_in_title and not explicit_agnostic:
        genotype_scope = "gene_specific"
        target_genes = genes_in_title
    else:
        genotype_scope = "gene_agnostic"
        target_genes = []

    axis = classify_axis(primary_text, study_type)
    repurposing = is_repurposing_trial(primary_text, intervention_types)

    return {
        "nct_id": nct_id,
        "url": f"https://clinicaltrials.gov/study/{nct_id}",
        "title": brief_title,
        "status": overall_status,
        "study_type": study_type,
        "phase": phase_str,
        "sponsor": lead_sponsor,
        "interventions": intervention_names,
        "intervention_types": sorted(set(intervention_types)),
        "genotype_scope": genotype_scope,
        "target_genes": target_genes,
        "axis": axis,
        "is_repurposing": repurposing,
        "countries": countries,
        "in_japan": bool(japan_sites),
        "in_us": in_us,
        "in_eu": in_eu,
        "japan_sites": japan_sites,
        "top_global_centers": top_global_centers,
        "contact_email": contact_emails[0] if contact_emails else "",
        "contact_name": contact_names[0] if contact_names else "",
        "min_age": min_age,
        "max_age": max_age,
        "primary_completion": primary_completion,
        "last_update": last_update,
        "source": "ClinicalTrials.gov",
    }


def compute_trial_diff(
    current_trials: list[dict[str, Any]],
    previous_trials: list[dict[str, Any]],
) -> dict[str, Any]:
    """前回の試験一覧と比較し、新規追加・ステータス変更を検出する。"""
    if not previous_trials:
        return {"has_baseline": False, "new_trials": [], "status_changed": []}

    prev_map = {t["nct_id"]: t for t in previous_trials if t.get("nct_id")}
    new_trials: list[dict[str, Any]] = []
    status_changed: list[dict[str, Any]] = []

    for cur in current_trials:
        nct = cur.get("nct_id", "")
        if not nct:
            continue
        if nct not in prev_map:
            new_trials.append(cur)
        else:
            prev_status = prev_map[nct].get("status", "")
            cur_status = cur.get("status", "")
            if prev_status != cur_status:
                status_changed.append(
                    {
                        "nct_id": nct,
                        "title": cur.get("title", ""),
                        "url": cur.get("url", ""),
                        "in_japan": cur.get("in_japan", False),
                        "old_status": prev_status,
                        "new_status": cur_status,
                    }
                )

    return {
        "has_baseline": True,
        "new_trials": new_trials,
        "status_changed": status_changed,
    }


def _load_previous_cache_trials(current_cache_name: str | None = None) -> list[dict[str, Any]]:
    """直近の1つ前のキャッシュから parsed trials を読み込む。"""
    cached = sorted(RAW_DIR.glob("matcher_*.json"))
    if current_cache_name:
        cached = [p for p in cached if p.name != current_cache_name]
    if not cached:
        return []
    prev_raw = json.loads(cached[-1].read_text(encoding="utf-8"))
    return [parse_study(s) for s in prev_raw.get("studies", [])]


def load_kb_japan_highlights() -> list[dict[str, Any]]:
    """knowledge_base から日本発・国内審査中の主要プログラムを抽出する。"""
    if not KB_PATH.exists():
        return []
    kb = json.loads(KB_PATH.read_text(encoding="utf-8"))
    programs = kb.get("programs", {})
    highlights: list[dict[str, Any]] = []

    japan_keys = ["MCO-010", "RV-001", "SENTAN-PVS-NP", "DSP-3077"]
    for key in japan_keys:
        prog = programs.get(key)
        if not prog:
            continue
        md = prog.get("message_design", {})
        primary_sources = prog.get("primary_sources", [])
        url = primary_sources[0]["url"] if primary_sources else ""
        highlights.append(
            {
                "program_id": key,
                "company": prog.get("company", ""),
                "phase": prog.get("current_phase", ""),
                "status": prog.get("status", ""),
                "axis": md.get("axis_label", ""),
                "genotype_scope": md.get("genotype_scope", ""),
                "summary": md.get("patient_summary", ""),
                "milestone": md.get("landing_milestone", ""),
                "url": url,
            }
        )
    return highlights


def filter_trials_by_region(
    trials: list[dict[str, Any]], region: str
) -> list[dict[str, Any]]:
    """指定された地域フィルタで試験を絞り込む。"""
    r = region.strip().lower()
    if r == "japan":
        return [t for t in trials if t.get("in_japan")]
    if r == "us":
        return [t for t in trials if t.get("in_us")]
    if r == "eu":
        return [t for t in trials if t.get("in_eu")]
    if r == "global-centers":
        return [t for t in trials if t.get("top_global_centers")]
    return trials


def match_trials_for_gene(
    trials: list[dict[str, Any]], gene: str, region: str = "all"
) -> dict[str, list[dict[str, Any]]]:
    """指定された遺伝子型・地域に応じて試験を分類・優先順位付けする。"""
    gene_upper = gene.strip().upper()
    is_unknown = gene_upper in ("", "UNKNOWN", "未確定", "不明")

    scoped_trials = filter_trials_by_region(trials, region)

    # 介入試験のみを治療候補とし、観察研究は別枠にする
    interventional = [t for t in scoped_trials if t["study_type"] == "INTERVENTIONAL"]
    observational = [t for t in scoped_trials if t["study_type"] != "INTERVENTIONAL"]

    status_rank = {
        "RECRUITING": 0,
        "NOT_YET_RECRUITING": 1,
        "AVAILABLE": 2,
        "ENROLLING_BY_INVITATION": 3,
        "ACTIVE_NOT_RECRUITING": 4,
    }

    def sort_key(t: dict[str, Any]) -> tuple[int, int, int, str]:
        phase_score = 0
        if "PHASE3" in t["phase"]:
            phase_score = 0
        elif "PHASE2" in t["phase"]:
            phase_score = 1
        elif "PHASE1" in t["phase"]:
            phase_score = 2
        else:
            phase_score = 3
        return (
            0 if t["in_japan"] else 1,
            status_rank.get(t["status"], 9),
            phase_score,
            t["nct_id"],
        )

    japan_trials = sorted([t for t in scoped_trials if t["in_japan"]], key=sort_key)
    global_center_trials = sorted(
        [t for t in interventional if t.get("top_global_centers")],
        key=lambda t: (
            status_rank.get(t["status"], 9),
            -len(t.get("top_global_centers", [])),
            0 if "PHASE3" in t["phase"] else (1 if "PHASE2" in t["phase"] else 2),
            t["nct_id"],
        ),
    )

    if is_unknown:
        gene_specific_matches: list[dict[str, Any]] = []
    else:
        gene_specific_matches = sorted(
            [t for t in interventional if gene_upper in t["target_genes"]],
            key=sort_key,
        )

    agnostic_slow = sorted(
        [
            t
            for t in interventional
            if t["genotype_scope"] == "gene_agnostic" and t["axis"].startswith("A軸")
        ],
        key=sort_key,
    )
    agnostic_restore = sorted(
        [
            t
            for t in interventional
            if t["genotype_scope"] == "gene_agnostic" and t["axis"].startswith("B軸")
        ],
        key=sort_key,
    )
    repurposing_trials = sorted(
        [t for t in interventional if t["is_repurposing"]],
        key=sort_key,
    )
    japan_observational = sorted(
        [t for t in observational if t["in_japan"]],
        key=sort_key,
    )

    # 遺伝子型別の試験数分布（遺伝子検査を受ける意味を可視化）
    gene_counts: dict[str, int] = {}
    for t in interventional:
        for g in t["target_genes"]:
            gene_counts[g] = gene_counts.get(g, 0) + 1
    top_genes = sorted(gene_counts.items(), key=lambda x: (-x[1], x[0]))

    return {
        "japan_trials": japan_trials,
        "global_center_trials": global_center_trials,
        "gene_specific_matches": gene_specific_matches,
        "agnostic_slow": agnostic_slow,
        "agnostic_restore": agnostic_restore,
        "repurposing_trials": repurposing_trials,
        "japan_observational": japan_observational,
        "top_genes": [{"gene": g, "count": c} for g, c in top_genes[:15]],
    }


def _status_badge(status: str) -> str:
    labels = {
        "RECRUITING": ("募集中", "badge-recruiting"),
        "NOT_YET_RECRUITING": ("募集開始前", "badge-soon"),
        "ACTIVE_NOT_RECRUITING": ("実施中（募集終了）", "badge-active"),
        "AVAILABLE": ("利用可能（EAP等）", "badge-recruiting"),
        "ENROLLING_BY_INVITATION": ("招待制募集", "badge-soon"),
    }
    label, cls = labels.get(status, (status, "badge-neutral"))
    return f'<span class="badge {cls}">{html.escape(label)}</span>'


def _render_trial_table(trials: list[dict[str, Any]], empty_msg: str) -> str:
    if not trials:
        return f"<p class=\"muted\">{html.escape(empty_msg)}</p>"
    rows = []
    for t in trials:
        japan_tag = '<span class="badge badge-jp">日本施設あり</span> ' if t["in_japan"] else ""
        center_tag = '<span class="badge badge-global">米欧トップ施設</span> ' if t.get("top_global_centers") else ""
        repurp_tag = '<span class="badge badge-repurp">既存薬/成分系</span> ' if t["is_repurposing"] else ""
        genes_txt = ", ".join(t["target_genes"]) if t["target_genes"] else "型不問"
        if t["japan_sites"]:
            sites_txt = "<br>".join(html.escape(s) for s in t["japan_sites"][:3])
        elif t.get("top_global_centers"):
            sites_txt = "<br>".join(html.escape(c) for c in t["top_global_centers"][:3])
        else:
            sites_txt = html.escape(", ".join(t["countries"][:4]) or "国情報なし")
        if t.get("contact_email"):
            sites_txt += f'<br><span class="sub">窓口: <a href="mailto:{html.escape(t["contact_email"])}">{html.escape(t["contact_email"])}</a></span>'
        interventions_txt = html.escape(", ".join(t["interventions"][:3]) or "-")
        rows.append(
            f"""
            <tr>
              <td>
                <a href="{html.escape(t['url'])}" target="_blank" rel="noopener">{html.escape(t['nct_id'])}</a><br>
                {_status_badge(t['status'])}
              </td>
              <td>
                {japan_tag}{center_tag}{repurp_tag}<strong>{html.escape(t['title'])}</strong><br>
                <span class="sub">介入: {interventions_txt} / 実施者: {html.escape(t['sponsor'])}</span>
              </td>
              <td>{html.escape(t['phase'])}</td>
              <td>{html.escape(t['axis'])}<br><span class="sub">対象: {html.escape(genes_txt)}</span></td>
              <td>{sites_txt}</td>
              <td>{html.escape(t['primary_completion'] or '-')}</td>
            </tr>
            """
        )
    return f"""
    <div class="table-wrap">
      <table>
        <thead>
          <tr>
            <th>試験ID / 状態</th>
            <th>試験名・介入・実施者</th>
            <th>フェーズ</th>
            <th>目的軸 / 遺伝子</th>
            <th>実施地域 / 国内施設</th>
            <th>主要完了予定</th>
          </tr>
        </thead>
        <tbody>
          {''.join(rows)}
        </tbody>
      </table>
    </div>
    """


def render_html(
    gene: str,
    fetched_at: str,
    total_active: int,
    matched: dict[str, Any],
    kb_japan: list[dict[str, Any]],
    diff_info: dict[str, Any] | None = None,
    region: str = "all",
    english_template: str = "",
    bci_visual_trials: list[dict[str, Any]] | None = None,
) -> str:
    gene_upper = gene.strip().upper()
    is_unknown = gene_upper in ("", "UNKNOWN", "未確定", "不明")
    gene_label = "未確定（これから遺伝子検査）" if is_unknown else gene_upper
    region_labels = {
        "all": "全世界（日本＋米欧）",
        "japan": "日本のみ",
        "us": "米国のみ",
        "eu": "欧州・英国のみ",
        "global-centers": "米欧主要眼科センターのみ",
    }
    region_label = region_labels.get(region.lower(), region)

    diff_section = ""
    if diff_info and diff_info.get("has_baseline"):
        new_count = len(diff_info.get("new_trials", []))
        chg_count = len(diff_info.get("status_changed", []))
        if new_count > 0 or chg_count > 0:
            chg_items = "".join(
                f'<li><a href="{html.escape(c["url"])}" target="_blank" rel="noopener">{html.escape(c["nct_id"])}</a> '
                f'({html.escape(c["old_status"])} → <strong>{html.escape(c["new_status"])}</strong>): {html.escape(c["title"])}</li>'
                for c in diff_info.get("status_changed", [])[:10]
            )
            new_items = "".join(
                f'<li><a href="{html.escape(n["url"])}" target="_blank" rel="noopener">{html.escape(n["nct_id"])}</a> '
                f'[{html.escape(n["status"])}]: {html.escape(n["title"])}</li>'
                for n in diff_info.get("new_trials", [])[:10]
            )
            diff_section = f"""
            <div class="alert-box">
              <strong>🔔 前回チェックからの差分を検知しました：</strong> 新規試験 {new_count}件 / ステータス変更 {chg_count}件
              <ul>{chg_items}{new_items}</ul>
            </div>
            """

    clinic_memo_section = ""
    if is_unknown:
        clinic_memo_section = """
        <section>
          <h2>📋 次の受診でそのまま使える「遺伝子検査・治験相談メモ」</h2>
          <p class="sub">遺伝子型がまだ分からない今は、以下をスマホ画面や紙で見せて主治医に相談するのが最速の第一歩です。</p>
          <pre>網膜色素変性症の将来の治療・治験に備えたいです。
1. 原因遺伝子を調べるため、網膜疾患パネル検査や遺伝カウンセリングを受けられる専門外来（大学病院・東京医療センター・神戸アイセンター等）へ紹介状をいただけますか。
2. JRPRPなどの自然経過レジストリに登録できる施設はありますか。
3. 国内で実施中の型不問試験（例：九州大学病院のピタバスタチンPLGAナノ粒子 NCT07774975 等）について、自分の現在の病期が対象になりうるか確認したいです。</pre>
        </section>
        """

    kb_cards = []
    for item in kb_japan:
        link_html = (
            f'<a href="{html.escape(item["url"])}" target="_blank" rel="noopener">一次ソースを確認</a>'
            if item["url"]
            else ""
        )
        kb_cards.append(
            f"""
            <div class="card">
              <div class="card-head">
                <strong>{html.escape(item['program_id'])}</strong>
                <span class="badge badge-jp">{html.escape(item['genotype_scope'] or '国内注目')}</span>
              </div>
              <p class="sub">{html.escape(item['company'])} / {html.escape(item['phase'])} / {html.escape(item['axis'])}</p>
              <p>{html.escape(item['milestone'] or item['status'])}</p>
              <p class="sub">{html.escape(item['summary'])}</p>
              <p>{link_html}</p>
            </div>
            """
        )

    gene_pills = "".join(
        f'<span class="gene-pill">{html.escape(item["gene"])}: {item["count"]}件</span>'
        for item in matched["top_genes"]
    )

    gene_specific_section = ""
    if not is_unknown:
        gene_specific_section = f"""
        <section>
          <h2>🎯 あなたの遺伝子型（{html.escape(gene_upper)}）に直接合致する介入試験（{len(matched['gene_specific_matches'])}件）</h2>
          {_render_trial_table(matched['gene_specific_matches'], f"{gene_upper} に特化した募集・実施中の介入試験は現在見つかりませんでした。下の『型不問』候補を確認してください。")}
        </section>
        """

    return f"""<!DOCTYPE html>
<html lang="ja">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>RP パーソナル治験マッチングレポート（遺伝子型: {html.escape(gene_label)}）</title>
  <style>
    :root {{
      --bg: #f8fafc;
      --surface: #ffffff;
      --text: #0f172a;
      --muted: #475569;
      --border: #cbd5e1;
      --accent: #1d4ed8;
      --accent-soft: #eff6ff;
      --jp-bg: #1e3a8a;
      --jp-text: #ffffff;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Hiragino Sans", "Noto Sans JP", sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.65;
    }}
    .container {{
      max-width: 1180px;
      margin: 0 auto;
      padding: 28px 20px 64px;
    }}
    header {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-left: 6px solid var(--accent);
      border-radius: 10px;
      padding: 22px 24px;
      margin-bottom: 24px;
    }}
    h1 {{ margin: 0 0 8px; font-size: 1.6rem; }}
    h2 {{ margin: 28px 0 12px; font-size: 1.25rem; border-bottom: 2px solid var(--border); padding-bottom: 6px; }}
    .meta {{ color: var(--muted); font-size: 0.92rem; margin: 4px 0; }}
    .notice {{
      background: #fefce8;
      border: 1px solid #ca8a04;
      color: #713f12;
      border-radius: 8px;
      padding: 12px 16px;
      margin: 16px 0 24px;
      font-size: 0.93rem;
    }}
    .alert-box {{
      background: #eff6ff;
      border: 1px solid #1d4ed8;
      color: #1e3a8a;
      border-radius: 8px;
      padding: 14px 18px;
      margin: 16px 0 24px;
      font-size: 0.93rem;
    }}
    .kpi-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
      gap: 14px;
      margin: 18px 0 24px;
    }}
    .kpi {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 16px;
    }}
    .kpi-label {{ color: var(--muted); font-size: 0.85rem; }}
    .kpi-val {{ font-size: 1.7rem; font-weight: 700; color: var(--accent); margin-top: 4px; }}
    .card-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
      gap: 14px;
    }}
    .card {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 16px;
    }}
    .card-head {{ display: flex; justify-content: space-between; align-items: center; gap: 8px; margin-bottom: 6px; }}
    .table-wrap {{
      overflow-x: auto;
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 10px;
    }}
    table {{ width: 100%; border-collapse: collapse; font-size: 0.92rem; }}
    th, td {{ padding: 11px 12px; border-bottom: 1px solid var(--border); text-align: left; vertical-align: top; }}
    th {{ background: #f1f5f9; font-weight: 700; color: var(--text); white-space: nowrap; }}
    tr:last-child td {{ border-bottom: none; }}
    a {{ color: var(--accent); text-decoration: underline; }}
    .sub {{ color: var(--muted); font-size: 0.84rem; }}
    .muted {{ color: var(--muted); }}
    .badge {{
      display: inline-block;
      padding: 2px 8px;
      border-radius: 999px;
      font-size: 0.78rem;
      font-weight: 700;
      margin-bottom: 3px;
    }}
    .badge-recruiting {{ background: #166534; color: #ffffff; }}
    .badge-soon {{ background: #92400e; color: #ffffff; }}
    .badge-active {{ background: #334155; color: #ffffff; }}
    .badge-jp {{ background: var(--jp-bg); color: var(--jp-text); }}
    .badge-global {{ background: #0f766e; color: #ffffff; }}
    .badge-repurp {{ background: #6b21a8; color: #ffffff; }}
    .badge-neutral {{ background: #475569; color: #ffffff; }}
    .gene-pills {{ display: flex; flex-wrap: wrap; gap: 8px; margin-top: 8px; }}
    .gene-pill {{
      background: var(--accent-soft);
      color: #1e3a8a;
      border: 1px solid #93c5fd;
      border-radius: 999px;
      padding: 4px 12px;
      font-size: 0.86rem;
      font-weight: 600;
    }}
    pre {{
      background: #0f172a;
      color: #f8fafc;
      padding: 14px 16px;
      border-radius: 8px;
      overflow-x: auto;
      font-size: 0.88rem;
    }}
  </style>
</head>
<body>
  <div class="container">
    <header>
      <h1>RP パーソナル治験マッチングレポート（国内＋海外主要センター対応）</h1>
      <p class="meta">設定遺伝子型: <strong>{html.escape(gene_label)}</strong> / 地域フィルタ: <strong>{html.escape(region_label)}</strong> / データ取得日時: {html.escape(fetched_at)} / ClinicalTrials.gov 活動中試験総数: {total_active}件</p>
    </header>

    <div class="notice">
      <strong>重要な前提：</strong>このレポートは ClinicalTrials.gov API v2 と一次情報知識ベースから自動抽出した参考資料です。治験への参加可否・治療方針は必ず主治医および実施施設にご確認ください。
    </div>

    {diff_section}
    {clinic_memo_section}

    <div class="kpi-grid">
      <div class="kpi">
        <div class="kpi-label">日本施設を含む活動中試験</div>
        <div class="kpi-val">{len(matched['japan_trials'])}件</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">米欧トップ眼科センター実施</div>
        <div class="kpi-val">{len(matched['global_center_trials'])}件</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">型不問・A軸（進行抑制）</div>
        <div class="kpi-val">{len(matched['agnostic_slow'])}件</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">型不問・B軸（視覚再建）</div>
        <div class="kpi-val">{len(matched['agnostic_restore'])}件</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">既存薬・成分転用系の介入試験</div>
        <div class="kpi-val">{len(matched['repurposing_trials'])}件</div>
      </div>
    </div>

    <section>
      <h2>🇯🇵 日本発・国内で優先注目すべきプログラム（知識ベース統合）</h2>
      <div class="card-grid">
        {''.join(kb_cards)}
      </div>
    </section>

    <section>
      <h2>🇯🇵 ClinicalTrials.gov で日本施設が登録されている活動中試験（{len(matched['japan_trials'])}件）</h2>
      {_render_trial_table(matched['japan_trials'], "現在 ClinicalTrials.gov 上で日本施設が明記された活動中試験はありません（jRCT単独登録の試験は上の国内注目プログラムおよび jRCT / 難病治験ウェブを確認してください）。")}
    </section>

    {gene_specific_section}

    <section>
      <h2>🛡️ 型不問・A軸（進行を遅らせる／網膜保護）の活動中介入試験（上位25件 / 全{len(matched['agnostic_slow'])}件）</h2>
      <p class="sub">遺伝子型がまだ不明な段階でも対象になりうる「進行抑制・保護」系の試験です。</p>
      {_render_trial_table(matched['agnostic_slow'][:25], "該当する試験がありませんでした。")}
    </section>

    <section>
      <h2>👁️ 型不問・B軸（視覚再建・再生）の活動中介入試験（上位20件 / 全{len(matched['agnostic_restore'])}件）</h2>
      <p class="sub">光遺伝学・iPS網膜シート・細胞治療・人工網膜など、重度低下後の視覚再建を狙う試験です。</p>
      {_render_trial_table(matched['agnostic_restore'][:20], "該当する試験がありませんでした。")}
    </section>

    <section>
      <h2>💊 既存薬・成分転用（ドラッグ・リポジショニング）系の活動中介入試験（{len(matched['repurposing_trials'])}件）</h2>
      <p class="sub">5〜10年の時間軸で最も実用化が速くなりやすい既存薬・保護成分の試験です。</p>
      {_render_trial_table(matched['repurposing_trials'], "該当する試験がありませんでした。")}
    </section>

    <section>
      <h2>✈️ 米国・欧州の主要眼科センターで実施中の介入試験（上位25件 / 全{len(matched['global_center_trials'])}件）</h2>
      <p class="sub">Bascom Palmer、Mass Eye and Ear、Johns Hopkins Wilmer、UPenn/Wills Eye、Moorfields、Oxford、Quinze-Vingts等の世界トップ拠点で進行中の試験です。自費渡航・国際セカンドオピニオンや治験相談の有力先になります。</p>
      {_render_trial_table(matched['global_center_trials'][:25], "指定条件に合致する米欧主要センター実施試験はありませんでした。")}
    </section>

    <section>
      <h2>🌍 海外主要眼科センターの国際患者窓口（International Patient Services）</h2>
      <p class="sub">海外で正規の承認治療・セカンドオピニオン・治験相談を自費で受ける場合の正規窓口です（未承認の商業クリニックではなく、大学病院・国立拠点を使用してください）。</p>
      <div class="card-grid">
        {''.join(f'<div class="card"><div class="card-head"><strong>{html.escape(name)}</strong><span class="badge badge-global">{html.escape(reg)}</span></div><p><a href="{html.escape(url)}" target="_blank" rel="noopener">公式窓口を開く</a></p></div>' for _kw, name, reg, url in TOP_GLOBAL_CENTERS[:8])}
      </div>
    </section>

    <section>
      <h2>✉️ 海外施設へそのまま送れる「英語問い合わせ・医療サマリー雛形」</h2>
      <p class="sub">テキスト版は <code>results/overseas_inquiry_template_en.txt</code> にも保存されています。日本の主治医に英文紹介状・OCT・視野・遺伝子検査結果を揃えてもらい、この雛形で国際窓口へ連絡します。</p>
      <pre>{html.escape(english_template)}</pre>
    </section>

    <section>
      <h2>🧠 次世代・最終セーフティネット監視：Neuralink Blindsight（脳インプラント視覚再建）</h2>
      <p class="sub">眼球や視神経をバイパスして脳の視覚野を直接刺激する次世代デバイス（初期はドット絵状の低解像度から開始予定）。ClinicalTrials.gov で Neuralink の視覚系ヒト試験が登録されたら自動検知します。</p>
      <div class="card" style="margin-bottom:14px;">
        <div class="card-head">
          <strong>Neuralink Blindsight</strong>
          <span class="badge badge-soon">FDA画期的医療機器指定済 / ヒト試験開始待ち</span>
        </div>
        <p class="sub">ClinicalTrials.gov 視覚系ヒト試験の登録数: <strong>{len(bci_visual_trials or [])}件</strong>（未登録の間は当局認可待ち。登録され次第、下の表に自動表示されます）</p>
        <p><a href="https://neuralink.com/patient-registry/" target="_blank" rel="noopener">Neuralink 公式 Patient Registry（将来の治験候補登録）</a></p>
      </div>
      {_render_trial_table(bci_visual_trials or [], "現在 ClinicalTrials.gov 上に Neuralink の視覚再建（Blindsight）ヒト臨床試験はまだ登録されていません。")}
    </section>

    <section>
      <h2>🧬 遺伝子検査が重要な理由：現在アクティブな遺伝子特異的試験の分布</h2>
      <p class="sub">遺伝子検査で原因遺伝子が判明したら、以下のコマンドを実行するだけで該当試験が最上位に抽出されます（地域フィルタも併用可能）。</p>
      <div class="gene-pills">{gene_pills}</div>
      <pre>uv run --with requests python src/analysis/trial_matcher.py --gene EYS
uv run --with requests python src/analysis/trial_matcher.py --gene USH2A --region global-centers
uv run --with requests python src/analysis/trial_matcher.py --gene unknown --region us</pre>
    </section>
  </div>
</body>
</html>
"""


def run(
    gene: str = "unknown", region: str = "all", offline: bool = False
) -> dict[str, Any]:
    raw = fetch_active_rp_trials(offline=offline)
    parsed = [parse_study(s) for s in raw.get("studies", [])]
    matched = match_trials_for_gene(parsed, gene, region=region)
    kb_japan = load_kb_japan_highlights()
    current_cache_name = f"matcher_{datetime.now().strftime('%Y%m%d')}.json"
    prev_trials = _load_previous_cache_trials(current_cache_name=current_cache_name)
    diff_info = compute_trial_diff(parsed, prev_trials)
    english_template = build_english_inquiry_template(
        gene=gene, top_center_trials=matched["global_center_trials"]
    )
    bci_visual_trials = fetch_bci_visual_trials(offline=offline)

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    output_json = {
        "gene": gene,
        "region": region,
        "fetched_at": raw.get("fetched_at", ""),
        "total_active_studies": len(parsed),
        "kb_japan_highlights": kb_japan,
        "bci_visual_watch": {
            "program": "Neuralink Blindsight",
            "ct_gov_registered_count": len(bci_visual_trials),
            "trials": bci_visual_trials,
            "registry_url": "https://neuralink.com/patient-registry/",
        },
        "diff": {
            "has_baseline": diff_info["has_baseline"],
            "new_count": len(diff_info["new_trials"]),
            "status_changed_count": len(diff_info["status_changed"]),
            "status_changed": diff_info["status_changed"],
        },
        "summary": {
            "japan_trials": len(matched["japan_trials"]),
            "global_center_trials": len(matched["global_center_trials"]),
            "gene_specific_matches": len(matched["gene_specific_matches"]),
            "agnostic_slow": len(matched["agnostic_slow"]),
            "agnostic_restore": len(matched["agnostic_restore"]),
            "repurposing_trials": len(matched["repurposing_trials"]),
        },
        "matched": matched,
    }

    json_path = RESULTS_DIR / "personal_trial_matches.json"
    html_path = RESULTS_DIR / "personal_trial_matches.html"
    en_template_path = RESULTS_DIR / "overseas_inquiry_template_en.txt"
    json_path.write_text(
        json.dumps(output_json, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    en_template_path.write_text(english_template, encoding="utf-8")
    html_path.write_text(
        render_html(
            gene=gene,
            fetched_at=raw.get("fetched_at", ""),
            total_active=len(parsed),
            matched=matched,
            kb_japan=kb_japan,
            diff_info=diff_info,
            region=region,
            english_template=english_template,
            bci_visual_trials=bci_visual_trials,
        ),
        encoding="utf-8",
    )
    return output_json


def main() -> None:
    parser = argparse.ArgumentParser(
        description="RPパーソナル治験マッチング＆国内・海外主要センタートラッカー"
    )
    parser.add_argument(
        "--gene",
        default="unknown",
        help="原因遺伝子名（未確定なら unknown、確定後は EYS / USH2A / RPGR など）",
    )
    parser.add_argument(
        "--region",
        default="all",
        choices=["all", "japan", "us", "eu", "global-centers"],
        help="地域フィルタ（all / japan / us / eu / global-centers）",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="最新のローカルキャッシュからオフライン実行する",
    )
    args = parser.parse_args()

    result = run(gene=args.gene, region=args.region, offline=args.offline)
    s = result["summary"]
    print(
        f"完了: 遺伝子型={args.gene} / 地域={args.region} / 活動中試験総数={result['total_active_studies']}件"
    )
    print(
        f"  日本施設あり: {s['japan_trials']}件 / 米欧トップ施設: {s['global_center_trials']}件 / "
        f"型不問(進行抑制): {s['agnostic_slow']}件 / 型不問(視覚再建): {s['agnostic_restore']}件 / 既存薬系: {s['repurposing_trials']}件"
    )
    print("出力:")
    print(f"  - {RESULTS_DIR / 'personal_trial_matches.json'}")
    print(f"  - {RESULTS_DIR / 'personal_trial_matches.html'}")
    print(f"  - {RESULTS_DIR / 'overseas_inquiry_template_en.txt'}")


if __name__ == "__main__":
    main()
