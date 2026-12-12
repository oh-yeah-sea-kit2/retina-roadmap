#!/usr/bin/env python3
"""Prepare an isolated Chrome launcher for the existing contrast checker.

Only a project-local copy is changed. AA thresholds and page probes are retained.
Chrome flags: https://github.com/GoogleChrome/chrome-launcher/blob/main/docs/chrome-flags-for-tools.md
"""
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
OLD = "'--headless', '--disable-gpu', '--hide-scrollbars', '--no-sandbox',"
NEW = """'--headless', '--disable-gpu', '--hide-scrollbars', '--use-mock-keychain',
    '--no-first-run', '--no-default-browser-check', '--disable-background-networking',
    '--user-data-dir=' + path.join(dir, 'profile-' + scheme),"""


def main():
    found = shutil.which('check-contrast')
    if not found:
        raise SystemExit('check-contrast が見つかりません。既存の共通検査ツールをPATHで指定してください。')
    source = Path(found).resolve()
    text = source.read_text(encoding='utf-8')
    destination = ROOT / 'tmp/qa-bin/check-contrast'
    if source == destination.resolve() and NEW in text:
        print(destination)
        return
    # Fail before writing when the shared tool has changed. Do not silently
    # patch an unknown launcher, a real browser profile, or the global tool.
    if text.count(OLD) != 1 or "const dir = mkdtempSync(" not in text:
        raise SystemExit('共通ツールの起動処理が変わっています。元の実装を確認してください。')
    text = text.replace(OLD, NEW)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(text, encoding='utf-8')
    destination.chmod(0o755)
    print(destination)


if __name__ == '__main__':
    main()
