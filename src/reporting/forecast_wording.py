"""計算済みの予測を、確定した予定と誤解させない表示へ変換する。"""
from math import isfinite
from typing import Any

from src.reporting.message_design import load_clinical_programs
from src.reporting.timeline_visualization import FORECAST_TRIAL_PREFERENCES, load_forecast_rows

REGIONAL_PROGRAMS = ('MCO-010', 'OCU400', 'VP-001', 'AGTC-501')


def forecast_window(row: dict[str, Any], prefix: str = '') -> str:
    """10〜90%点を表示する。同年でも架空の幅を足さない。"""
    try:
        lo = float(row[f'{prefix}pct10_approval_year'])
        hi = float(row[f'{prefix}pct90_approval_year'])
    except (KeyError, ValueError, TypeError):
        return '幅は未算出'
    if not isfinite(lo) or not isfinite(hi) or hi < lo:
        return '幅は未算出'
    if round(lo) == round(hi):
        return f'{lo:.0f}年頃（モデルの10〜90%点は同年）'
    return f'{lo:.0f}〜{hi:.0f}年頃'


def regional_forecast_table(prefix: str = '') -> str:
    """地域別ページも現在のCSVを参照し、古い固定年を再掲しない。"""
    programs = load_clinical_programs().get('programs', {})
    rows = load_forecast_rows()
    table = ['| 治療法 | 開発企業・研究機関 | 予測の幅（到達した場合の10〜90%点） |', '|---|---|---|']
    for pid in REGIONAL_PROGRAMS:
        trial_ids = programs.get(pid, {}).get('trial_ids', [])
        candidates = [rows[tid] for tid in trial_ids if tid in rows]
        preferred = FORECAST_TRIAL_PREFERENCES.get(pid)
        row = rows.get(preferred) if preferred in trial_ids else None
        # 登録順でなく、本サイトの既存タイムラインと同じ中央値順。
        if row is None and candidates:
            row = min(candidates, key=lambda item: float(item['median_approval_year']))
        company = programs.get(pid, {}).get('company', '未記録').replace('|', '&#124;')
        table.append(f'| {pid} | {company} | {forecast_window(row or {}, prefix)} |')
    return '\n'.join(table)
