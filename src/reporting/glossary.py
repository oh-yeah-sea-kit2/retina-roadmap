#!/usr/bin/env python3
"""First-occurrence glossary annotations for patient-facing pages."""

from __future__ import annotations

from dataclasses import dataclass
from html import escape
import re

from bs4 import BeautifulSoup, NavigableString


@dataclass(frozen=True)
class GlossaryTerm:
    term: str
    title: str
    reading: str | None = None


GLOSSARY_TERMS = [
    GlossaryTerm("網膜色素変性症", "もうまくしきそへんせいしょう", "もうまくしきそへんせいしょう"),
    GlossaryTerm("光受容体", "ひかりじゅようたい", "ひかりじゅようたい"),
    GlossaryTerm("遺伝子治療", "遺伝子を補う・働きを調整するなどして治療を目指す方法", "いでんしちりょう"),
    GlossaryTerm("神経保護", "しんけいほご", "しんけいほご"),
    GlossaryTerm("型不問", "どの遺伝子変異でも対象になりうる治療"),
    GlossaryTerm("型特異", "特定の遺伝子変異がある人のみ対象"),
    GlossaryTerm("モンテカルロシミュレーション", "条件を変えた多数のシナリオを計算し、結果の幅や確率を見積もる方法"),
    GlossaryTerm("Fast Track", "重大な病気の未充足の医療ニーズに向け、開発や審査を効率化するFDAの制度。承認を保証しない"),
    GlossaryTerm("BLA", "生物学的製剤の販売承認をFDAに求める申請。申請と承認は別"),
    GlossaryTerm("Phase 1/2a", "第1相と第2相の初期を組み合わせ、安全性や有効性を調べる臨床試験"),
    GlossaryTerm("Phase 1/2", "第1相と第2相を組み合わせ、安全性や有効性を調べる臨床試験"),
    GlossaryTerm("Phase 2/3", "第2相と第3相を組み合わせ、有効性や安全性を調べる臨床試験"),
    GlossaryTerm("Phase 1", "第1相：主に安全性や用量を調べる段階"),
    GlossaryTerm("Phase 2", "第2相：有効性や副作用を調べる段階"),
    GlossaryTerm("Phase 3", "第3相：より多くの人で有効性や安全性を確認する段階。承認を保証しない"),
    GlossaryTerm("第3相", "より多くの人で有効性や安全性を確認する段階。承認を保証しない"),
    GlossaryTerm("EAP", "拡大アクセスプログラム（承認前の特例投与）"),
    GlossaryTerm("iPS細胞", "人工多能性幹細胞（体細胞から作られる万能細胞）"),
    GlossaryTerm("光遺伝学", "遺伝子操作で光への感度を神経細胞に持たせる技術"),
    GlossaryTerm("RdCVF", "錐体保護因子（Rod-derived Cone Viability Factor）"),
]


SKIP_TAGS = {"abbr", "a", "code", "pre", "script", "style", "title", "rt", "ruby"}


def _make_markup(term: GlossaryTerm) -> str:
    escaped_title = escape(term.title, quote=True)
    if term.reading:
        return (
            f'<ruby class="term-ruby">'
            f'<abbr class="term-abbr" title="{escaped_title}">{escape(term.term)}</abbr>'
            f'<rt>{escape(term.reading)}</rt>'
            f'</ruby>'
        )
    return f'<abbr class="term-abbr" title="{escaped_title}">{escape(term.term)}</abbr>'


def _is_skipped(node: NavigableString) -> bool:
    parent = node.parent
    while parent is not None:
        if getattr(parent, "name", None) in SKIP_TAGS:
            return True
        parent = parent.parent
    return False


def annotate_first_terms(html_content: str,
                         terms: list[GlossaryTerm] | None = None) -> str:
    """Wrap the first body occurrence of each glossary term with abbr/ruby."""
    soup = BeautifulSoup(html_content, "html.parser")
    root = soup.body or soup
    terms = GLOSSARY_TERMS if terms is None else terms

    for term in terms:
        if any(tag.get_text() == term.term for tag in root.select("abbr.term-abbr")):
            continue
        # Do not annotate BLA inside another word or Phase 1 inside Phase 1/2a.
        pattern = re.compile(
            (r"(?<![A-Za-z0-9])" if term.term[0].isascii() else "")
            + re.escape(term.term)
            + (r"(?![A-Za-z0-9/])" if term.term[-1].isdigit()
               else r"(?![A-Za-z0-9])" if term.term[-1].isascii() else "")
        )
        for node in list(root.find_all(string=True)):
            match = pattern.search(str(node))
            if _is_skipped(node) or match is None:
                continue
            fragment = BeautifulSoup(_make_markup(term), "html.parser")
            node.replace_with(
                NavigableString(str(node)[:match.start()]),
                *list(fragment.contents),
                NavigableString(str(node)[match.end():]),
            )
            break

    return str(soup)
