"""パーソナル治験マッチングおよび既存薬転用探索ツールのユニットテスト。"""

from __future__ import annotations

from src.analysis.repurposing_scout import (
    classify_evidence_tier,
    mine_novel_candidates_from_abstracts,
)
from src.analysis.trial_matcher import (
    build_english_inquiry_template,
    classify_axis,
    compute_trial_diff,
    detect_target_genes,
    detect_top_global_centers,
    filter_trials_by_region,
    is_repurposing_trial,
    match_trials_for_gene,
)


def test_detect_target_genes_handles_short_and_long_symbols():
    assert detect_target_genes("Gene Therapy for RPGR-associated X-linked RP") == ["RPGR"]
    assert detect_target_genes("Natural History of EYS and USH2A Retinitis Pigmentosa") == [
        "USH2A",
        "EYS",
    ]
    # 小文字の普通単語に短い遺伝子名(EYS/RHO/MAK)が誤検知されないこと
    assert detect_target_genes("A study of eyes and making progress in rho-like proteins") == []


def test_classify_axis():
    assert classify_axis("Optogenetic MCO-010 therapy for severe RP", "INTERVENTIONAL").startswith("B軸")
    assert classify_axis("Oral N-acetylcysteine (NAC) to slow cone loss", "INTERVENTIONAL").startswith("A軸")
    assert classify_axis("Natural history registry for RP", "OBSERVATIONAL") == "観察・自然歴研究"


def test_is_repurposing_trial():
    assert is_repurposing_trial("Pitavastatin nanoparticle intravitreal study", ["DRUG"]) is True
    assert is_repurposing_trial("AAV2 gene therapy for RPGR", ["GENETIC"]) is False
    assert is_repurposing_trial("Antioxidant supplement trial", ["DIETARY_SUPPLEMENT"]) is True


def test_match_trials_for_gene_unknown_and_specific():
    sample_trials = [
        {
            "nct_id": "NCT00000001",
            "study_type": "INTERVENTIONAL",
            "status": "RECRUITING",
            "phase": "PHASE3",
            "in_japan": False,
            "genotype_scope": "gene_specific",
            "target_genes": ["RPGR"],
            "axis": "A軸（進行抑制・保護）",
            "is_repurposing": False,
        },
        {
            "nct_id": "NCT00000002",
            "study_type": "INTERVENTIONAL",
            "status": "NOT_YET_RECRUITING",
            "phase": "PHASE1",
            "in_japan": True,
            "genotype_scope": "gene_agnostic",
            "target_genes": [],
            "axis": "A軸（進行抑制・保護）",
            "is_repurposing": True,
        },
        {
            "nct_id": "NCT00000003",
            "study_type": "INTERVENTIONAL",
            "status": "RECRUITING",
            "phase": "PHASE2",
            "in_japan": False,
            "genotype_scope": "gene_agnostic",
            "target_genes": [],
            "axis": "B軸（視覚再建・再生）",
            "is_repurposing": False,
        },
    ]

    unknown_res = match_trials_for_gene(sample_trials, "unknown")
    assert len(unknown_res["gene_specific_matches"]) == 0
    assert [t["nct_id"] for t in unknown_res["japan_trials"]] == ["NCT00000002"]
    assert [t["nct_id"] for t in unknown_res["agnostic_slow"]] == ["NCT00000002"]
    assert [t["nct_id"] for t in unknown_res["agnostic_restore"]] == ["NCT00000003"]
    assert [t["nct_id"] for t in unknown_res["repurposing_trials"]] == ["NCT00000002"]

    rpgr_res = match_trials_for_gene(sample_trials, "rpgr")
    assert [t["nct_id"] for t in rpgr_res["gene_specific_matches"]] == ["NCT00000001"]


def test_classify_evidence_tier_ordering():
    tier_active, score_active = classify_evidence_tier(False, 2, 1, 20, 8)
    tier_preclin, score_preclin = classify_evidence_tier(False, 0, 0, 15, 5)
    tier_warn, score_warn = classify_evidence_tier(True, 3, 0, 30, 4)

    assert "進行中" in tier_active
    assert "豊富" in tier_preclin
    assert "陰性・要注意" in tier_warn
    assert score_active > score_preclin > score_warn


def test_compute_trial_diff_detects_new_and_status_change():
    prev = [
        {"nct_id": "NCT07774975", "status": "NOT_YET_RECRUITING", "title": "SENTAN", "url": "https://example.com/1", "in_japan": True}
    ]
    cur = [
        {"nct_id": "NCT07774975", "status": "RECRUITING", "title": "SENTAN", "url": "https://example.com/1", "in_japan": True},
        {"nct_id": "NCT99999999", "status": "RECRUITING", "title": "New Trial", "url": "https://example.com/2", "in_japan": False},
    ]
    diff = compute_trial_diff(cur, prev)
    assert diff["has_baseline"] is True
    assert len(diff["new_trials"]) == 1
    assert diff["new_trials"][0]["nct_id"] == "NCT99999999"
    assert len(diff["status_changed"]) == 1
    assert diff["status_changed"][0]["old_status"] == "NOT_YET_RECRUITING"
    assert diff["status_changed"][0]["new_status"] == "RECRUITING"


def test_mine_novel_candidates_from_abstracts():
    articles = [
        {
            "pmid": "12345678",
            "pubdate": "2025",
            "title": "Combination repurposing of ibuprofen and fenofibrate in rd10 mouse model",
            "journal": "Test Journal",
            "url": "https://pubmed.ncbi.nlm.nih.gov/12345678/",
            "abstract": "We tested a synergistic combination of ibuprofen and fenofibrate in rd10 retinitis pigmentosa mice.",
        }
    ]
    hits = mine_novel_candidates_from_abstracts(articles)
    names = [h["drug_name"] for h in hits]
    assert any("Ibuprofen" in n for n in names)
    assert any("Fenofibrate" in n for n in names)
    assert all("rd10マウス" in h["models"] for h in hits)
    assert all(h["combination_mentions"] == 1 for h in hits)


def test_detect_top_global_centers_and_region_filter():
    locations = [
        {"facility": "Bascom Palmer Eye Institute", "city": "Miami", "country": "United States"},
        {"facility": "Moorfields Eye Hospital", "city": "London", "country": "United Kingdom"},
    ]
    centers = detect_top_global_centers(locations)
    assert any("Bascom Palmer" in c for c in centers)
    assert any("Moorfields" in c for c in centers)

    trials = [
        {"nct_id": "NCT1", "in_japan": True, "in_us": False, "in_eu": False, "top_global_centers": []},
        {"nct_id": "NCT2", "in_japan": False, "in_us": True, "in_eu": False, "top_global_centers": centers},
    ]
    assert [t["nct_id"] for t in filter_trials_by_region(trials, "global-centers")] == ["NCT2"]
    assert [t["nct_id"] for t in filter_trials_by_region(trials, "us")] == ["NCT2"]
    assert [t["nct_id"] for t in filter_trials_by_region(trials, "japan")] == ["NCT1"]


def test_build_english_inquiry_template():
    tpl_unknown = build_english_inquiry_template("unknown", [{"nct_id": "NCT05537220"}])
    assert "International Self-Pay Patient Inquiry" in tpl_unknown
    assert "NCT05537220" in tpl_unknown
    assert "Scheduled / in progress" in tpl_unknown

    tpl_gene = build_english_inquiry_template("EYS", [])
    assert "Confirmed Causative Gene: EYS" in tpl_gene


def test_independence_blueprint_loads_all_six_domains():
    from src.analysis.build_independence_blueprint import load_blueprint

    bp = load_blueprint()
    domains = bp.get("domains", [])
    assert len(domains) == 6
    levels = {d["effectiveness_level"] for d in domains}
    assert levels == {"high", "medium", "uncertain"}



