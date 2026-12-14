# 머니체크 — myseo1004.github.io

매일 아침 한 편씩, 돈이 되는 정보를 정리해 발행하는 정적 블로그입니다.
서버 · 데이터베이스 · 유료 호스팅 없이 **GitHub Pages**로 돌아가고, 글은 **마크다운 파일 하나**로 추가됩니다.

- 사이트 주소: https://myseo1004.github.io/
- RSS: https://myseo1004.github.io/rss.xml
- 사이트맵: https://myseo1004.github.io/sitemap.xml

## 구조

```
site.json          사이트 이름·소개·주소, 카테고리, 애드센스/쿠팡 ID
posts/*.md         글 1편 = 파일 1개 (머리말 + 본문 마크다운)
posts/<slug>/      빌드 결과: 글 상세 페이지 (index.html)
assets/style.css   디자인 (외부 폰트·프레임워크 없음)
assets/posts/      글 대표 이미지
assets/og-default.jpg  기본 공유 썸네일
build.py           빌드 스크립트 (파이썬 표준 라이브러리만 사용)
publish.sh         빌드 → 커밋 → 푸시 (한 줄 발행)
index.html         빌드 결과: 홈
category/<slug>/   빌드 결과: 카테고리 목록
page/<n>/          빌드 결과: 2페이지 이후
sitemap.xml · robots.txt · rss.xml   빌드 결과 (자동 갱신)
```

## 새 글 발행

1. `posts/` 에 마크다운 파일을 하나 만든다. 파일 이름이 주소가 된다.
   (예: `posts/2026-12-15-year-end-tax.md` → `/posts/2026-12-15-year-end-tax/`)

```markdown
---
title: 글 제목
description: 검색 결과와 공유 카드에 나오는 1~2문장 요약
date: 2026-12-15
category: 절세
tags: 연말정산, 세액공제, 소득공제
image: /assets/posts/2026-12-15-year-end-tax.jpg
image_alt: 대표 이미지 설명
featured: true
---

본문 마크다운. `##` 제목은 자동으로 목차에 들어간다.
```

2. 대표 이미지를 `assets/posts/` 에 넣는다. (1200×630, JPG 권장)
3. 발행한다.

```bash
./publish.sh "2026-12-15 연말정산 소득공제 정리"
```

`publish.sh` 가 `build.py` 를 실행해 글 목록·상세 페이지·`sitemap.xml`·`robots.txt`·`rss.xml` 을 다시 만들고,
바뀐 파일을 커밋해 `main` 에 푸시합니다. 푸시 후 1분 안에 사이트에 반영됩니다.

## 매일 자동 발행 루틴 (예약 작업이 하는 일)

1. `posts/` 에 새 마크다운 1편 작성 (주제·키워드 선정 → 본문 → 이미지 생성)
2. 이미지 저장: `assets/posts/<slug>.jpg`
3. `./publish.sh "<날짜> <제목>"`
4. `https://myseo1004.github.io/` 접속 확인

글은 서로 겹치지 않게 `posts/` 의 기존 제목·태그를 먼저 확인하고, 카테고리(절세·지원금·재테크·생활정보)를 돌아가며 배분합니다.

## 광고 · 제휴 붙이는 곳

`site.json` 의 `ads` 값만 채우면 코드 수정 없이 슬롯이 켜집니다.

```json
"ads": {
  "adsense_client": "ca-pub-0000000000000000",
  "adsense_slot_top": "1234567890",
  "adsense_slot_article": "0987654321",
  "coupang_partner_id": "AF0000000",
  "show_placeholders": false
}
```

- 애드센스 승인 전에는 `show_placeholders: true` 로 두면 자리 표시(`AD`)가 보입니다. 승인 후 `false` 로 바꾸고 위 ID를 채우세요.
- 글별 제휴 상품은 머리말에 `coupang:` 목록을 추가하면 그 글 하단에 상품 박스가 생깁니다.
- 광고가 켜지면 `<head>` 에 애드센스 스크립트가 자동으로 들어갑니다.

## 디자인 · SEO

- 모바일 우선 반응형, 다크 모드 자동, 시스템 폰트 사용(웹폰트 로딩 없음)
- 모든 글에 고유 `title`·`description`·`canonical`, OpenGraph·Twitter 카드, JSON-LD(`BlogPosting`)
- `robots.txt`·`sitemap.xml`·`rss.xml` 자동 생성, `.nojekyll` 포함
- 구글 서치콘솔 · 네이버 서치어드바이저에는 `sitemap.xml` 주소를 제출하면 됩니다.

## 주의

- 개인정보(이름·주소·소득·가족 사정)는 절대 글에 넣지 않습니다. 공개 저장소이므로 모든 내용이 검색에 노출됩니다.
- 모든 글은 공식 자료(정부 부처, 국세청, 공공기관)를 확인해 쓰고, 기준일을 명시합니다.
