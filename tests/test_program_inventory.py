from pathlib import Path
from bs4 import BeautifulSoup
from src.reporting.message_design import load_clinical_programs, program_inventory_summary
from src.reporting.build_updates_page import generate_html


def test_inventory_counts_every_program_and_retains_phases():
    kb = {'programs': {'A': {'current_phase': 'Phase 1/2'}, 'B': {'current_phase': 'Preclinical'}, 'C': {'current_phase': 'Phase 1/2'}}}
    text = BeautifulSoup(program_inventory_summary(kb), 'html.parser').get_text()
    assert '3件' in text
    assert 'Phase 1/2: 2件' in text
    assert 'Preclinical: 1件' in text
    assert '前臨床' in text
    assert '15種類' not in text


def test_inventory_handles_empty_and_html_values():
    assert '0件' in program_inventory_summary({'programs': {}})
    soup = BeautifulSoup(program_inventory_summary({'programs': {'A': {'current_phase': '<script>evil</script>'}}}), 'html.parser')
    assert not soup.find('script')
    assert '<script>evil</script>' in soup.get_text()


def test_every_knowledge_base_entry_is_visible_with_stored_fields():
    kb = load_clinical_programs()
    soup = BeautifulSoup(generate_html(kb, {}), 'html.parser')
    rows = soup.select('#programs tbody tr')
    assert len(rows) == len(kb['programs'])
    headers = [th.get_text() for th in soup.select('#programs thead th')]
    for required in ['企業', '対象', '治療方式', 'Phase', '一次ソース']:
        assert required in headers
    for row in rows:
        cells = row.find_all('td')
        program = kb['programs'][cells[0].get_text(strip=True)]
        assert program.get('target', '未記録') in cells[3].get_text()
        assert program.get('modality', '未記録') in cells[4].get_text()
    assert soup.select_one('#programs caption')


def test_published_count_and_destination_match_current_data():
    kb = load_clinical_programs()
    landing = BeautifulSoup(Path('docs/public/index.html').read_text(), 'html.parser')
    assert landing.select_one('.program-inventory-count strong').get_text() == f"{len(kb['programs'])}件"
    assert landing.find('a', href='updates.html#programs')
    updates = BeautifulSoup(Path('docs/public/updates.html').read_text(), 'html.parser')
    assert len(updates.select('#programs tbody tr')) == len(kb['programs'])
