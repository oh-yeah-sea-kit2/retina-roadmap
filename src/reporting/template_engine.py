"""Repository-authored templates for HTML pages and Markdown report sections."""
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import markdown
from bs4 import BeautifulSoup
from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape
from markupsafe import Markup, escape

from src.reporting.html_utils import auto_link_urls, make_tables_responsive

TEMPLATE_ROOT = Path(__file__).resolve().parents[2] / 'templates'


class ReportGenerator:
    """Render local templates, escaping HTML data and rejecting missing fields.

    Templates and the markdown filter are for trusted repository content. This is
    not an HTML sanitizer or a sandbox for templates supplied by remote users.
    """

    def __init__(self, template_root: Path = TEMPLATE_ROOT):
        self.env = Environment(
            loader=FileSystemLoader(str(template_root)),
            autoescape=select_autoescape(('html', 'xml'), default_for_string=True),
            undefined=StrictUndefined,
            keep_trailing_newline=True,
        )
        self.env.filters['markdown'] = self.markdown_filter
        self.env.filters['autolink'] = self.autolink_filter

    @staticmethod
    def markdown_filter(value: str) -> Markup:
        """Convert trusted Markdown, including repository-authored inline HTML."""
        soup = BeautifulSoup(markdown.markdown(str(value), extensions=['tables', 'fenced_code', 'extra']), 'html.parser')
        # Link text nodes only: SVG namespaces and other HTML attributes are not URLs to link.
        for node in list(soup.find_all(string=True)):
            if not node.find_parent(['a', 'code', 'pre', 'script', 'style']) and 'http' in str(node):
                linked = auto_link_urls(str(escape(str(node))))
                node.replace_with(BeautifulSoup(linked, 'html.parser'))
        return Markup(make_tables_responsive(str(soup)))

    @staticmethod
    def autolink_filter(value: str) -> Markup:
        """Escape plain text before turning http(s) URLs into links."""
        return Markup(auto_link_urls(str(escape(value))))

    def generate_report(self, template_name: str, data: dict[str, Any], **context: Any) -> str:
        return self.env.get_template(template_name).render(
            data=data, generated_at=datetime.now(timezone.utc), **data, **context,
        )


def main() -> None:
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--guide', action='store_true', required=True,
                        help='Rebuild docs/TEMPLATE_GUIDE.html from its Markdown source')
    parser.parse_args()
    root = TEMPLATE_ROOT.parent
    content = (root / 'docs/TEMPLATE_GUIDE.md').read_text(encoding='utf-8')
    output = ReportGenerator().generate_report('guides/template_guide.html', {'content': content})
    (root / 'docs/TEMPLATE_GUIDE.html').write_text(output, encoding='utf-8')


if __name__ == '__main__':
    main()
