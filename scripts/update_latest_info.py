#!/usr/bin/env python3
"""check:変更候補の確認 / quick:既存データで再生成 / full:取得・計算・再生成。"""
import argparse
import os
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.updates.trial_check import run_check

REPORT_BUILDERS=('build_report','build_updates_page','build_action_guide_html','convert_md_to_html','build_static_pages')


def run_pipeline(mode: str, root: Path, timeout: float) -> None:
    if mode=='full':
        from src.fetch_trials import fetch_clinical_trials
        from src.fetch_papers import fetch_papers
        # Functions still return None on failure; do not proceed with stale inputs.
        previous=Path.cwd()
        try:
            os.chdir(root)
            if fetch_clinical_trials() is None:
                raise RuntimeError('Clinical trial fetch failed')
            if fetch_papers() is None:
                raise RuntimeError('PubMed fetch failed')
        finally:
            os.chdir(previous)
    modules=(['src.ingest.parameters','src.sim.timeline_sim'] if mode=='full' else [])
    modules += ['src.reporting.'+name for name in REPORT_BUILDERS]
    for module in modules:
        print('実行: '+module,flush=True)
        subprocess.run([sys.executable,'-m',module],cwd=root,env={**os.environ,'PYTHONPATH':str(root)},check=True,timeout=timeout)


def main(argv=None) -> int:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode',choices=('check','quick','full'),nargs='?',default='check')
    parser.add_argument('--output-dir',type=Path,default=ROOT/'tmp/update-check')
    parser.add_argument('--baseline',type=Path)
    parser.add_argument('--timeout',type=float,default=600)
    args=parser.parse_args(argv)
    if args.timeout<=0:parser.error('--timeout must be positive')
    if args.mode=='check':
        result=run_check(ROOT,args.output_dir,baseline=args.baseline)
        print(f"確認結果: {result['status']} / レポート: {args.output_dir/'report.html'}")
        return 0 if result['status']=='success' else 1
    try:
        run_pipeline(args.mode,ROOT,args.timeout)
    except (RuntimeError,subprocess.SubprocessError,OSError) as error:
        print('更新失敗: '+type(error).__name__,file=sys.stderr)
        return 1
    print('再生成が完了しました。知識ベースの医療情報は変更していません。')
    return 0


if __name__=='__main__':
    raise SystemExit(main())
