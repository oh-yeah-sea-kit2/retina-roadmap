import pytest
from src.reporting.forecast_wording import forecast_window, regional_forecast_table
from src.reporting.site_metadata import render_metadata_placeholders
from src.reporting.html_template import get_html_template

@pytest.mark.parametrize('row,expected', [
    ({'pct10_approval_year':2027,'pct90_approval_year':2030}, '2027〜2030年頃'),
    ({'pct10_approval_year':2027,'pct90_approval_year':2027}, '2027年頃（モデルの10〜90%点は同年）'),
    ({}, '幅は未算出'),
    ({'pct10_approval_year':float('nan'),'pct90_approval_year':2027}, '幅は未算出'),
    ({'pct10_approval_year':2030,'pct90_approval_year':2027}, '幅は未算出'),
])
def test_window(row, expected):
    assert forecast_window(row) == expected

def test_japan_is_not_a_fixed_offset():
    row = {'pct10_approval_year':2027,'pct90_approval_year':2030,'japan_pct10_approval_year':2028,'japan_pct90_approval_year':2035}
    assert forecast_window(row, 'japan_') == '2028〜2035年頃'

def test_regional_pages_use_current_csv():
    for prefix in ['', 'japan_']:
        table = regional_forecast_table(prefix)
        assert table.count('\n|') == 5
        assert '10〜90%点' in table
        assert 'MCO-010' in table
    assert '{{ regional_' not in render_metadata_placeholders('{{ regional_us_forecasts }}\n{{ regional_japan_forecasts }}')

def test_default_metadata_does_not_promise_a_year_or_fixed_count():
    html = get_html_template('test')
    assert '最速2027年' not in html
    assert '2032年' not in html
    assert '15種類' not in html
