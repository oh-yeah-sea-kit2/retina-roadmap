#!/usr/bin/env python3
"""ローカルデータの差分を確認し、必要な生成工程だけを実行する。"""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.updates.manager import PROJECT_ROOT, UpdateManager


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('check', 'run'), nargs='?', default='check')
    parser.add_argument('--root', type=Path, default=PROJECT_ROOT)
    parser.add_argument('--timeout', type=float, default=600, help='1工程の制限秒数')
    parser.add_argument('--force', action='store_true', help='全生成工程を実行（runのみ）')
    args = parser.parse_args(argv)
    if args.force and args.mode != 'run':
        parser.error('--force requires run')
    manager = UpdateManager(args.root, timeout=args.timeout)
    if args.mode == 'check':
        print(json.dumps({'plan': manager.plan(), 'updates_needed': manager.check_updates_needed()}, ensure_ascii=False, indent=2))
        return 0
    event = manager.run(force=args.force)
    print(json.dumps({'status': event['status'], 'stages': event['stages'],
                      'changed_files': len(event['files']), 'program_changes': len(event['program_changes'])}, ensure_ascii=False, indent=2))
    return 1 if event['status'] == 'failed' else 0


if __name__ == '__main__':
    raise SystemExit(main())
