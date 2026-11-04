from pathlib import Path
import pytest
from bs4 import BeautifulSoup
from src.reporting.link_check import check_public_links

ROOT = Path(__file__).resolve().parents[1] / 'docs/public'


def test_all_public_local_references_resolve():
    count, broken = check_public_links(ROOT)
    assert count > 100
    assert broken == []


@pytest.mark.parametrize('page', ['patient_guide.html', 'faq.html', 'detailed_analysis.html', 'regional_approval_timeline.html', 'medical_info.html'])
def test_expected_public_pages_have_content_and_home_navigation(page):
    soup = BeautifulSoup((ROOT / page).read_text(), 'html.parser')
    assert soup.find('h1')
    assert len(soup.get_text(strip=True)) > 500
    assert soup.find('a', href='index.html')
    # 臨床試験の『Phase 2/3準備中』は公開ページ自体の準備中表示ではない。
    assert '準備中' not in soup.h1.get_text()
    assert 'このページは現在準備中です' not in soup.get_text()


def test_missing_files_and_fragments_and_escaped_paths(tmp_path):
    (tmp_path / 'sub').mkdir()
    (tmp_path / 'a b.html').write_text('<h1 id="日本語">content</h1>')
    (tmp_path / 'sub/index.html').write_text('''<h1 id="here">test</h1>
<a href="../a%20b.html?x=1#%E6%97%A5%E6%9C%AC%E8%AA%9E">ok</a>
<a href="#here">ok</a><a href="missing.html">missing</a>
<a href="../a%20b.html#missing">bad</a><img src="missing.png">
<a href="https://example.com/">external</a><a href="mailto:a@example.com">mail</a>
''')
    count, broken = check_public_links(tmp_path)
    assert count == 5
    assert {item.url for item in broken} == {'missing.html', '../a%20b.html#missing', 'missing.png'}


def test_directory_links_and_escaping_public_root(tmp_path):
    (tmp_path / 'sub').mkdir()
    (tmp_path / 'sub/index.html').write_text('<h1 id="top">ok</h1>')
    (tmp_path / 'index.html').write_text('<a href="sub/">ok</a><a href="../private.html">bad</a>')
    _, broken = check_public_links(tmp_path)
    assert len(broken) == 1
    assert broken[0].reason == '公開ディレクトリ外への参照'
