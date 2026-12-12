---
description: 保存済みデータとの差分確認、または指定モードの再生成
argument-hint: '[check|quick|full]'
allowed-tools: Bash, Read
---

モードは `${ARGUMENTS:-check}`。不明な引数では処理せず使い方を表示する。

- `check`（既定）: ClinicalTrials.govを全ページ取得し、保存済みrawとの差分を `tmp/update-check/` のJSON・Markdown・HTMLに出す。知識ベース・確認日・予測・公開HTMLは変更しない。
- `quick`: 既存のデータと予測を使い、既存5ビルダーで公開ページだけ再生成する。ネットワーク取得・シミュレーションは行わない。
- `full`: ClinicalTrials.gov・PubMedを取得し、パラメータ推定・シミュレーション・公開ページ生成を順に行う。取得失敗時は中断する。知識ベースの医療情報を自動マージしない。

checkは `PYTHONPATH=. uv run --no-project --python 3.11 --with-requirements requirements.txt python scripts/update_latest_info.py check`。
quick/fullは重い処理なので `mac2 run -d <絶対worktree> -- 'PYTHONPATH=. uv run --no-project --python 3.11 --with-requirements requirements.txt python scripts/update_latest_info.py <モード>'`。

候補と原文を確認し、知識ベースへ反映する判断は別に行う。原典を確認したことにして確認日を進めない。コミット・push・PR・Issueの操作・公開は、このコマンドの呼出しだけでは許可されない。明示の指示がある操作だけ行う。
