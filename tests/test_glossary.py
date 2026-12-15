from bs4 import BeautifulSoup
import pytest
from src.reporting.glossary import GlossaryTerm, annotate_first_terms


def test_annotation_is_idempotent_and_first_only():
    text = '<body>Phase 1 and Phase 1; BLA and BLA</body>'
    once = annotate_first_terms(text)
    assert annotate_first_terms(once) == once
    assert len(BeautifulSoup(once, 'html.parser').select('abbr.term-abbr')) == 2


def test_escaped_body_and_definitions_remain_text():
    source = '<p>&lt;img src=x onerror=evil()&gt; BLA &amp; &lt;b&gt;text&lt;/b&gt;</p>'
    result = BeautifulSoup(annotate_first_terms(source), 'html.parser')
    assert result.find('img') is None
    assert result.find('b') is None
    assert result.p.get_text() == '<img src=x onerror=evil()> BLA & <b>text</b>'
    malicious = GlossaryTerm('<x>', '"<&', '<script>')
    result = BeautifulSoup(annotate_first_terms('<p>&lt;x&gt;</p>', [malicious]), 'html.parser')
    assert result.find('script') is None
    assert result.abbr['title'] == '"<&'
    assert result.abbr.get_text() == '<x>'


def test_combined_phases_and_word_boundaries():
    result = BeautifulSoup(annotate_first_terms('<p>BLAST Phase 1/2a Phase 1/2 Phase 2/3 Phase 3 Phase 1</p>'), 'html.parser')
    assert [a.get_text() for a in result.select('abbr')] == ['Phase 1/2a', 'Phase 1/2', 'Phase 2/3', 'Phase 3', 'Phase 1']
    assert '<abbr' in annotate_first_terms('<p>RdCVF/RdCVFL</p>')


@pytest.mark.parametrize('tag', ['a', 'code', 'pre', 'script', 'style', 'title'])
def test_non_body_or_interactive_text_is_untouched(tag):
    source = f'<{tag}>BLA</{tag}><p>BLA</p>'
    result = BeautifulSoup(annotate_first_terms(source), 'html.parser')
    assert result.find(tag).get_text() == 'BLA'
    assert result.find(tag).find('abbr') is None
    assert result.p.abbr is not None


def test_no_terms_and_visible_glossary():
    assert '<abbr' not in annotate_first_terms('<p>BLA</p>', [])
    from src.reporting.build_faq_page import generate_html
    html = BeautifulSoup(generate_html(), 'html.parser')
    assert html.find(id='glossary') is not None
    for word in ['モンテカルロシミュレーション', 'Fast Track', 'Phase 1', 'Phase 2', 'Phase 3', 'BLA', '光遺伝学治療']:
        assert word in html.get_text()
    assert len(html.select('a[href^="https://www.fda.gov/"]')) >= 3
