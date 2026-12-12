from pathlib import Path
import pytest
from bs4 import BeautifulSoup
from jinja2 import UndefinedError
from src.reporting.template_engine import ReportGenerator


def test_html_escapes_data_and_missing_values_fail(tmp_path):
    (tmp_path/'test.html').write_text('{{ name }} {{ data.name }}')
    generator=ReportGenerator(tmp_path)
    rendered=generator.generate_report('test.html', {'name':'<img src=x>'})
    assert '<img' not in rendered
    assert rendered.count('&lt;img src=x&gt;') == 2
    with pytest.raises(UndefinedError):
        generator.generate_report('test.html', {})


def test_markdown_is_trusted_and_autolink_escapes_text(tmp_path):
    (tmp_path/'test.html').write_text('{{ body|markdown }} {{ text|autolink }}')
    output=ReportGenerator(tmp_path).generate_report('test.html', {
        'body':'**太字**\n\n<table><tr><td>セル</td></tr></table>',
        'text':'<img src=x> https://example.com/?a=1&b=2',
    })
    soup=BeautifulSoup(output,'html.parser')
    assert soup.strong.get_text()=='太字'
    assert soup.td.get_text()=='セル'
    assert soup.img is None
    assert soup.a['href']=='https://example.com/?a=1&b=2'
    svg = ReportGenerator.markdown_filter('<svg xmlns="http://www.w3.org/2000/svg"><text>図</text></svg>')
    parsed = BeautifulSoup(str(svg), 'html.parser')
    assert parsed.svg['xmlns'] == 'http://www.w3.org/2000/svg'
    assert parsed.a is None


def test_template_path_does_not_depend_on_cwd(tmp_path,monkeypatch):
    monkeypatch.chdir(tmp_path)
    result=ReportGenerator().generate_report('report/paper_year_row.md.j2', {'year':'2026','count':'3'})
    assert result=='| 2026 | 3 |\n'


def test_actual_report_keeps_tables_links_and_data(tmp_path):
    from src.reporting.build_report import load_all_data, generate_markdown_report, convert_to_html
    data=load_all_data()
    content=generate_markdown_report(data)
    target=tmp_path/'report.html'
    convert_to_html(content,target)
    soup=BeautifulSoup(target.read_text(),'html.parser')
    assert len(soup.select('table')) >= 4
    assert soup.find(id='main-content') is not None
    assert soup.find('a',href='regional_approval_timeline.html') is not None
    assert str(data['forecasts'].iloc[0]['NCTId']) in soup.get_text()
    assert '{{' not in target.read_text()
    assert '{get_color_palette_css()}' not in target.read_text()
