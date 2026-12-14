#!/usr/bin/env bash
# 머니체크 발행 스크립트 — 빌드 후 커밋·푸시까지 한 번에.
# 사용법: ./publish.sh "커밋 메시지"   (메시지를 생략하면 날짜·시각으로 자동 생성)
set -euo pipefail
cd "$(dirname "$0")"

msg="${1:-발행: $(date '+%Y-%m-%d %H:%M')}"

python3 build.py

git add -A
if git diff --cached --quiet; then
  echo "변경된 내용이 없습니다."
  exit 0
fi

git -c user.name="myseo1004" -c user.email="myseo1004@users.noreply.github.com" commit -m "$msg"
git push origin main
echo "발행 완료: https://myseo1004.github.io/"
