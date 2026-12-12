"""公開静的ページのローカルリンク・画像・スクリプト参照を通信なしで検査する。"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote, urlsplit

from bs4 import BeautifulSoup


@dataclass(frozen=True)
class BrokenReference:
    page: str
    url: str
    reason: str


def check_public_links(public_dir: Path) -> tuple[int, list[BrokenReference]]:
    public_dir = public_dir.resolve()
    documents = {page.resolve(): BeautifulSoup(page.read_text(encoding='utf-8'), 'html.parser')
                 for page in sorted(public_dir.rglob('*.html'))}
    count = 0
    broken = []
    for page, soup in documents.items():
        for tag in soup.find_all(['a', 'img', 'script', 'link']):
            url = tag.get('href') if tag.name in {'a', 'link'} else tag.get('src')
            if not url:
                continue
            parsed = urlsplit(url)
            if parsed.scheme or parsed.netloc:
                continue
            count += 1
            path = unquote(parsed.path)
            target = ((public_dir / path.lstrip('/')) if path.startswith('/')
                      else page.parent / path).resolve() if path else page
            if target.is_dir():
                target = target / 'index.html'
            reason = None
            if not target.is_relative_to(public_dir):
                reason = '公開ディレクトリ外への参照'
            elif not target.is_file():
                reason = 'ファイルが存在しない'
            elif parsed.fragment and target.suffix == '.html':
                fragment = unquote(parsed.fragment)
                document = documents.get(target)
                if document is None:
                    document = BeautifulSoup(target.read_text(encoding='utf-8'), 'html.parser')
                if not document.find(id=fragment) and not document.find('a', attrs={'name': fragment}):
                    reason = 'ページ内の移動先が存在しない'
            if reason:
                broken.append(BrokenReference(str(page.relative_to(public_dir)), url, reason))
    return count, broken


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('public_dir', nargs='?', type=Path, default=Path(__file__).resolve().parents[2] / 'docs/public')
    args = parser.parse_args()
    count, broken = check_public_links(args.public_dir)
    print(f'ローカル参照: {count}件 / 不正な参照: {len(broken)}件')
    for item in broken:
        print(f'{item.page}: {item.url} ({item.reason})')
    return 1 if broken else 0


if __name__ == '__main__':
    raise SystemExit(main())
