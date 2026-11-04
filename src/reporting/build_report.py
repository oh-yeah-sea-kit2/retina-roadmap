#!/usr/bin/env python3
"""
分析結果を統合してMarkdownレポートを生成し、HTMLに変換する。
"""

import pandas as pd
from markupsafe import Markup
from src.reporting.template_engine import ReportGenerator
from pathlib import Path
from datetime import datetime
import json
import yaml
import logging
from src.reporting.html_utils import convert_markdown_to_html, get_responsive_table_css, get_color_palette_css
from src.reporting.message_design import (
    build_trial_program_index,
    get_message_design,
    load_clinical_programs,
    program_for_forecast_row,
)
from src.reporting.site_metadata import (
    create_build_metadata,
    load_build_metadata,
    update_public_html_metadata,
    update_readme_badge,
)

from src.reporting.arrival_visualization import render_arrival_probability, arrival_chart_css

logger = logging.getLogger(__name__)
REPORT_GENERATOR = ReportGenerator()


def load_all_data():
    """全ての分析結果を読み込む"""
    data = {}

    # 臨床試験データ
    data['trials'] = pd.read_parquet("data/processed/clinical_trials.parquet")

    # 文献データ
    data['papers'] = pd.read_csv("data/processed/papers.csv")

    # パラメータ
    with open("data/processed/parameters.yaml", "r") as f:
        data['parameters'] = yaml.safe_load(f)

    # 予測結果
    data['forecasts'] = pd.read_csv("results/forecasts.csv")

    # 感度分析
    data['sensitivity'] = pd.read_csv("results/sensitivity_analysis.csv")

    # サイト共通メタデータ
    data['site_metadata'] = load_build_metadata()

    # 治療の患者向け分類
    data['clinical_programs_kb'] = load_clinical_programs()

    return data


def generate_markdown_report(data):
    """Markdownレポートを生成"""

    site_metadata = data.get('site_metadata', {})
    build_datetime = site_metadata.get('site_last_updated_datetime', "")
    clinical_snapshot = site_metadata.get('clinical_trials_snapshot_date', "")

    phase_rates = data['parameters']['phase_success_rates']
    phase_rate_summary = ", ".join(
        f"{phase.replace('PHASE', 'Phase ')}: {stats['success_rate']:.1%}"
        for phase, stats in phase_rates.items()
        if phase in ["PHASE1", "PHASE2", "PHASE3"]
    )
    kb = data.get('clinical_programs_kb', {})
    programs = kb.get("programs", {})
    trial_index = build_trial_program_index(programs)
    forecasts_by_year = data['forecasts'].sort_values("median_approval_year")
    earliest = forecasts_by_year.iloc[0] if len(forecasts_by_year) else None
    earliest_year = (
        f"{earliest['median_approval_year']:.0f}年"
        if earliest is not None else "未算出"
    )
    earliest_program = (
        program_for_forecast_row(earliest.to_dict(), programs, trial_index)
        if earliest is not None else None
    )
    earliest_label = earliest_program or (
        earliest["BriefTitle"][:40] + "..." if earliest is not None else "未算出"
    )

    # アクティブな試験を抽出
    active_status = ["RECRUITING", "ACTIVE_NOT_RECRUITING", "NOT_YET_RECRUITING", "ENROLLING_BY_INVITATION"]
    active_trials = data['trials'][data['trials']['Status'].isin(active_status)]

    # Markdownコンテンツ
    content = REPORT_GENERATOR.generate_report(
        'report/summary.md.j2', {
            'build_datetime': f'{build_datetime}',
            'clinical_snapshot': f'{clinical_snapshot}',
            'pubmed_snapshot': f"{site_metadata.get('pubmed_snapshot_date', clinical_snapshot)}",
            'arrival_probability_chart': f'{render_arrival_probability()}',
            'earliest_year': f'{earliest_year}',
            'earliest_label': f'{earliest_label}',
            'active_trial_count': f'{len(active_trials)}',
            'phase_rate_summary': f'{phase_rate_summary}',
            'display_cap': f"{data['parameters'].get('success_rate_policy', {}).get('display_cap', 0.911):.0%}",
            'trial_count': f"{len(data['trials'])}",
            'recruiting_trial_count': f"{len(data['trials'][data['trials']['Status'].isin(['RECRUITING', 'ACTIVE_NOT_RECRUITING', 'NOT_YET_RECRUITING'])])}",
            'completed_trial_count': f"{len(data['trials'][data['trials']['Status'] == 'COMPLETED'])}",
            'paper_count': f"{len(data['papers'])}",
            'first_paper_year': f"{data['papers']['Year'].min():.0f}",
            'last_paper_year': f"{data['papers']['Year'].max():.0f}",
        },
    )

    # 年別論文数を追加
    recent_papers = data['papers'][data['papers']['Year'] >= 2020]
    year_counts = recent_papers['Year'].value_counts().sort_index(ascending=False)
    for year, count in year_counts.head(5).items():
        content += REPORT_GENERATOR.generate_report(
            'report/paper_year_row.md.j2', {
                'year': f'{year:.0f}',
                'count': f'{count}',
            },
        )

    content += REPORT_GENERATOR.generate_report(
        'report/forecast_intro.md.j2', {
            'simulation_count': f"{data['parameters']['simulation_parameters']['n_simulations']}",
        },
    )

    # 上位10プログラムを表示
    top_programs = data['forecasts'].head(10)
    for _, row in top_programs.iterrows():
        # 日本承認予測があるかチェック
        if 'japan_median_approval_year' in row:
            japan_approval = f"{row['japan_median_approval_year']:.0f}年"
        else:
            japan_approval = "N/A"
        phase_rate = row.get('phase_historical_success_rate', row['success_rate'])
        cumulative_probability = row.get('cumulative_approval_probability', row['success_rate'])
        program_id = program_for_forecast_row(row.to_dict(), programs, trial_index)
        design = get_message_design(programs.get(program_id, {})) if program_id else {
            "axis_label": "分類未設定",
            "genotype_scope": "未分類",
        }
        content += REPORT_GENERATOR.generate_report(
            'report/forecast_row.md.j2', {
                'row_NCTId': f"{row['NCTId']}",
                'row_BriefTitle_40': f"{row['BriefTitle'][:40]}",
                'design_axis_label': f"{design['axis_label']}",
                'design_genotype_scope': f"{design['genotype_scope']}",
                'row_Phase': f"{row['Phase']}",
                'row_SponsorName': f"{row['SponsorName']}",
                'phase_rate': f'{phase_rate:.1%}',
                'cumulative_probability': f'{cumulative_probability:.1%}',
                'row_median_approval_year': f"{row['median_approval_year']:.0f}",
                'japan_approval': f'{japan_approval}',
                'row_pct10_approval_year': f"{row['pct10_approval_year']:.0f}",
                'row_pct90_approval_year': f"{row['pct90_approval_year']:.0f}",
            },
        )

    content += REPORT_GENERATOR.generate_report('report/japan_intro.md.j2', {})
    # 上位10プログラムの日本承認予測を詳細表示
    top10_programs = data['forecasts'].head(10)
    if len(top10_programs) > 0 and 'japan_median_approval_year' in top10_programs.columns:
        content += REPORT_GENERATOR.generate_report('report/japan_header.md.j2', {})
        for _, row in top10_programs.iterrows():
            if 'japan_median_approval_year' in row:
                japan_ci = f"[{row.get('japan_pct10_approval_year', 'N/A'):.0f}, {row.get('japan_pct90_approval_year', 'N/A'):.0f}]"
                delay_years = row.get('japan_median_delay_years', 5.0)
                content += REPORT_GENERATOR.generate_report(
                    'report/japan_row.md.j2', {
                        'row_NCTId': f"{row['NCTId']}",
                        'row_median_approval_year': f"{row['median_approval_year']:.0f}",
                        'row_japan_median_approval_year': f"{row['japan_median_approval_year']:.0f}",
                        'japan_ci': f'{japan_ci}',
                        'delay_years': f'{delay_years:.1f}',
                    },
                )
    else:
        # フォールバック（日本承認データがない場合）
        content += REPORT_GENERATOR.generate_report('report/japan_fallback.md.j2', {})

    content += REPORT_GENERATOR.generate_report(
        'report/modalities.md.j2', {
            'gene_trial_count': f"{len(data['trials'][data['trials']['BriefTitle'].str.contains('gene|AAV|vector', case=False, na=False)])}",
            'cell_trial_count': f"{len(data['trials'][data['trials']['BriefTitle'].str.contains('cell|stem|transplant|iPSC|iPS', case=False, na=False)])}",
            'drug_trial_count': f"{len(data['trials'][data['trials']['BriefTitle'].str.contains('tablet|oral|drug', case=False, na=False)])}",
        },
    )

    # 感度分析の上位要因
    top_sensitivity = data['sensitivity'].nlargest(5, 'impact_years', keep='all')
    for _, row in top_sensitivity.iterrows():
        if abs(row['impact_years']) > 0:
            content += REPORT_GENERATOR.generate_report(
                'report/sensitivity_row.md.j2', {
                    'row_parameter': f"{row['parameter']}",
                    'row_change': f"{row['change']}",
                    'row_impact_years': f"{row['impact_years']:+.1f}",
                },
            )

    content += REPORT_GENERATOR.generate_report(
        'report/conclusion.md.j2', {
            'clinical_snapshot': f'{clinical_snapshot}',
        },
    )

    return content


def convert_to_html(markdown_content, output_file):
    """Render trusted repository Markdown using the report template."""
    final_html = REPORT_GENERATOR.generate_report(
        'pages/report.html', {
            'content': Markup(convert_markdown_to_html(markdown_content)),
            'palette_css': Markup(get_color_palette_css()),
            'table_css': Markup(get_responsive_table_css()),
        },
    )
    Path(output_file).write_text(final_html, encoding='utf-8')


def main():
    """メイン実行関数"""

    site_metadata = create_build_metadata()

    logger.info("Loading data...")
    data = load_all_data()

    logger.info("Generating Markdown report...")
    markdown_content = generate_markdown_report(data)

    # Markdownファイルを保存
    docs_dir = Path("docs")
    docs_dir.mkdir(exist_ok=True)
    content_dir = docs_dir / "content" / "main"
    content_dir.mkdir(parents=True, exist_ok=True)
    public_dir = docs_dir / "public"
    public_dir.mkdir(exist_ok=True)

    md_file = content_dir / "index.md"
    with open(md_file, 'w', encoding='utf-8') as f:
        f.write(markdown_content)
    logger.info("Markdown report saved to: %s", md_file)

    # HTMLに変換
    logger.info("Converting to HTML...")
    html_file = public_dir / "report.html"
    convert_to_html(markdown_content, html_file)
    logger.info("HTML report saved to: %s", html_file)

    # トップページとFAQも生成元から再生成
    from src.reporting.build_accessible_summary_html import build_accessible_summary
    from src.reporting.build_landing_page import build_landing_page
    from src.reporting.build_faq_page import build_faq_page
    from src.reporting.build_japan_action_guide_html import build_japan_action_guide
    build_landing_page(site_metadata)
    build_faq_page(site_metadata)
    build_japan_action_guide(site_metadata)
    build_accessible_summary(site_metadata)
    logger.info("Landing page, FAQ, Japan action guide, and accessible summary regenerated")

    # 画像ファイルをコピー
    import shutil
    figs_src = Path("results/figs")
    images_dst = public_dir / "images"
    images_dst.mkdir(exist_ok=True)

    # 既存の画像を削除してから新しい画像をコピー
    for old_img in images_dst.glob("*.png"):
        old_img.unlink()

    for img_file in figs_src.glob("*.png"):
        shutil.copy2(img_file, images_dst / img_file.name)
    logger.info("Figures copied to: %s", images_dst)

    # 生成済みページとREADMEのメタデータをSSOTに揃える
    update_landing_page_date(public_dir, site_metadata)
    update_public_html_metadata(public_dir, site_metadata)
    update_readme_badge(site_metadata)

    logger.info("Report generation complete!")


def update_landing_page_date(public_dir: Path, site_metadata=None):
    """ランディングページ（index.html）の最終更新日をビルドメタデータに揃える"""
    import re

    index_file = public_dir / "index.html"
    if not index_file.exists():
        logger.warning("Landing page not found at %s", index_file)
        return

    site_metadata = site_metadata or load_build_metadata()
    site_date = site_metadata.get("site_last_updated", "")
    data_date = site_metadata.get("clinical_trials_snapshot_date", "")

    content = index_file.read_text(encoding='utf-8')

    # 最終更新日のパターンを探して置換
    pattern = r'最終更新: \d{4}年\d{1,2}月\d{1,2}日'
    replacement = f'最終更新: {site_date}'

    new_content = re.sub(pattern, replacement, content)
    if "データ取得:" not in new_content:
        new_content = new_content.replace(
            "データソース: ClinicalTrials.gov, PubMed |",
            f"データソース: ClinicalTrials.gov, PubMed | データ取得: {data_date} |",
        )

    if new_content != content:
        index_file.write_text(new_content, encoding='utf-8')
        logger.info("Landing page date updated to: %s", site_date)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    main()
