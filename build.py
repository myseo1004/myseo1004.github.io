#!/usr/bin/env python3
"""머니체크 — 정적 블로그 빌드 스크립트 (외부 라이브러리 없이 동작).

사용법
  python3 build.py                 # posts/ 를 읽어 사이트 전체를 다시 만든다
  python3 build.py --placeholders  # 광고·제휴 자리 표시를 강제로 켜서 미리보기

구조
  site.json        사이트 설정(이름, 주소, 애드센스/쿠팡 ID, 카테고리)
  posts/*.md       글 1편 = 파일 1개 (맨 위 머리말 + 본문 마크다운)
  assets/          CSS · 이미지 (posts/ 아래 글 이미지 포함)
  build.py         이 스크립트. 실행하면 HTML · sitemap.xml · robots.txt · rss.xml 생성

새 글 발행은 posts/ 에 .md 파일 하나를 추가하고 `./publish.sh` 를 실행하면 끝난다.
"""

from __future__ import annotations

import html
import json
import re
import shutil
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent
POSTS_DIR = ROOT / "posts"
OUT_POSTS = ROOT / "posts"          # posts/<slug>/index.html 이 생성된다
SITE_FILE = ROOT / "site.json"
KST = timezone(timedelta(hours=9))

PLACEHOLDERS_OVERRIDE: bool | None = None


# ---------------------------------------------------------------- 설정 ----

def load_site() -> dict:
    cfg = json.loads(SITE_FILE.read_text(encoding="utf-8"))
    cfg.setdefault("name", "머니체크")
    cfg.setdefault("tagline", "매일 아침, 돈이 되는 정보 한 편")
    cfg.setdefault("description", "절세·지원금·재테크를 매일 한 편씩 정리하는 경제 매거진.")
    cfg.setdefault("base_url", "https://myseo1004.github.io")
    cfg.setdefault("language", "ko")
    cfg.setdefault("author", "머니체크 편집부")
    cfg.setdefault("email", "")
    cfg.setdefault("posts_per_page", 12)
    cfg.setdefault("ads", {})
    cfg["ads"].setdefault("adsense_client", "")      # 예: ca-pub-1234567890123456
    cfg["ads"].setdefault("adsense_slot_top", "")
    cfg["ads"].setdefault("adsense_slot_article", "")
    cfg["ads"].setdefault("coupang_partner_id", "")  # 예: AF1234567
    cfg["ads"].setdefault("show_placeholders", True)
    cfg.setdefault("categories", [])
    cfg["base_url"] = cfg["base_url"].rstrip("/")
    return cfg


# ------------------------------------------------------------- 마크다운 ----

def parse_front_matter(raw: str) -> tuple[dict, str]:
    meta: dict = {}
    text = raw
    if raw.startswith("---"):
        parts = raw.split("---", 2)
        if len(parts) >= 3:
            block = parts[1]
            text = parts[2].lstrip("\n")
            for line in block.strip().splitlines():
                if ":" not in line:
                    continue
                key, value = line.split(":", 1)
                key = key.strip()
                value = value.strip()
                if value.startswith("[") and value.endswith("]"):
                    meta[key] = [v.strip().strip("'\"") for v in value[1:-1].split(",") if v.strip()]
                elif value.lower() in ("true", "false"):
                    meta[key] = value.lower() == "true"
                else:
                    meta[key] = value.strip().strip("'\"")
    return meta, text


def inline(text: str) -> str:
    s = html.escape(text, quote=False)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)", r"<em>\1</em>", s)
    s = re.sub(
        r"\[([^\]]+)\]\((https?://[^)\s]+)\)",
        r'<a href="\2" rel="noopener" target="_blank">\1</a>',
        s,
    )
    return s


def slug_id(index: int) -> str:
    return f"sec{index}"


def md_to_blocks(text: str) -> tuple[list[dict], list[dict]]:
    """마크다운을 블록 목록으로 바꾼다. 각 블록은 {"tag": ..., "html": ...}."""
    lines = text.replace("\r\n", "\n").split("\n")
    blocks: list[dict] = []
    para: list[str] = []
    heading_no = 0
    toc: list[dict] = []
    i = 0

    def flush_para() -> None:
        nonlocal para
        if para:
            blocks.append({"tag": "p", "html": "<p>" + inline(" ".join(para).strip()) + "</p>"})
            para = []

    list_kind = None
    list_items: list[str] = []

    def flush_list() -> None:
        nonlocal list_kind, list_items
        if list_kind and list_items:
            tag = "ul" if list_kind == "ul" else "ol"
            rendered = []
            for it in list_items:
                m = re.match(r"^\[( |x|X)\]\s+(.*)$", it)
                if m:
                    done = m.group(1).lower() == "x"
                    rendered.append(
                        f'<li class="task{" is-done" if done else ""}">'
                        f'<span class="box" aria-hidden="true"></span>{inline(m.group(2))}</li>'
                    )
                else:
                    rendered.append(f"<li>{inline(it)}</li>")
            items = "".join(rendered)
            blocks.append({"tag": tag, "html": f"<{tag}>{items}</{tag}>"})
        list_kind, list_items = None, []

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        # 코드 블록
        if stripped.startswith("```"):
            flush_para(); flush_list()
            lang = stripped[3:].strip()
            i += 1
            code: list[str] = []
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code.append(lines[i])
                i += 1
            i += 1
            body = html.escape("\n".join(code))
            cls = f' class="language-{html.escape(lang)}"' if lang else ""
            blocks.append({"tag": "pre", "html": f"<pre><code{cls}>{body}</code></pre>"})
            continue

        # 빈 줄
        if not stripped:
            flush_para(); flush_list()
            i += 1
            continue

        # 수평선
        if re.fullmatch(r"(-{3,}|\*{3,})", stripped):
            flush_para(); flush_list()
            blocks.append({"tag": "hr", "html": "<hr>"})
            i += 1
            continue

        # 제목
        m = re.match(r"^(#{1,6})\s+(.*)$", stripped)
        if m:
            flush_para(); flush_list()
            level = len(m.group(1))
            title = m.group(2).strip()
            if level == 2:
                heading_no += 1
                sid = slug_id(heading_no)
                toc.append({"id": sid, "text": title})
                blocks.append({"tag": "h2", "html": f'<h2 id="{sid}">{inline(title)}</h2>', "id": sid})
            else:
                shown = min(max(level, 2), 6)
                blocks.append({"tag": f"h{shown}", "html": f"<h{shown}>{inline(title)}</h{shown}>"})
            i += 1
            continue

        # 표
        if stripped.startswith("|") and i + 1 < len(lines) and re.match(r"^\|[\s:\-|]+\|?$", lines[i + 1].strip()):
            flush_para(); flush_list()
            header_cells = [c.strip() for c in stripped.strip("|").split("|")]
            i += 2
            rows: list[list[str]] = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            thead = "".join(f"<th>{inline(c)}</th>" for c in header_cells)
            tbody = "".join(
                "<tr>" + "".join(f"<td>{inline(c)}</td>" for c in row) + "</tr>" for row in rows
            )
            blocks.append({
                "tag": "table",
                "html": f'<div class="table-wrap"><table><thead><tr>{thead}</tr></thead><tbody>{tbody}</tbody></table></div>',
            })
            continue

        # 인용
        if stripped.startswith(">"):
            flush_para(); flush_list()
            quote: list[str] = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                quote.append(lines[i].strip()[1:].strip())
                i += 1
            blocks.append({"tag": "blockquote", "html": "<blockquote><p>" + inline(" ".join(quote)) + "</p></blockquote>"})
            continue

        # 목록
        m_ul = re.match(r"^[-*]\s+(.*)$", stripped)
        m_ol = re.match(r"^\d+[.)]\s+(.*)$", stripped)
        if m_ul or m_ol:
            flush_para()
            kind = "ul" if m_ul else "ol"
            if list_kind and list_kind != kind:
                flush_list()
            list_kind = kind
            list_items.append((m_ul or m_ol).group(1))
            i += 1
            continue

        # 일반 문단
        flush_list()
        para.append(stripped)
        i += 1

    flush_para()
    flush_list()
    return blocks, toc


# ---------------------------------------------------------------- 글 ----

def load_posts(cfg: dict) -> list[dict]:
    cat_map = {c["name"]: c for c in cfg["categories"]}
    posts: list[dict] = []
    for path in sorted(POSTS_DIR.glob("*.md")):
        raw = path.read_text(encoding="utf-8")
        meta, body = parse_front_matter(raw)
        slug = meta.get("slug") or path.stem
        blocks, toc = md_to_blocks(body)
        cat_name = meta.get("category", "생활정보")
        cat = cat_map.get(cat_name) or {"name": cat_name, "slug": "etc", "description": ""}
        text_only = re.sub(r"<[^>]+>", "", " ".join(b["html"] for b in blocks))
        posts.append({
            "slug": slug,
            "title": meta.get("title", slug),
            "description": meta.get("description", ""),
            "date": meta.get("date", "1970-01-01"),
            "updated": meta.get("updated", meta.get("date", "")),
            "category": cat["name"],
            "category_slug": cat["slug"],
            "tags": meta.get("tags", []) if isinstance(meta.get("tags"), list) else [],
            "image": meta.get("image", ""),
            "image_alt": meta.get("image_alt", meta.get("title", "")),
            "featured": bool(meta.get("featured", False)),
            "draft": bool(meta.get("draft", False)),
            "blocks": blocks,
            "toc": toc,
            "minutes": max(1, round(len(text_only) / 550)),
            "source_path": path,
        })
    posts = [p for p in posts if not p["draft"]]
    posts.sort(key=lambda p: (p["date"], p["slug"]), reverse=True)
    return posts


def url_for(path: str) -> str:
    return path


# --------------------------------------------------------------- 조각 ----

def esc(s: str) -> str:
    return html.escape(s, quote=True)


def ad_slot(cfg: dict, slot: str, kind: str = "inline") -> str:
    ads = cfg["ads"]
    client = ads.get("adsense_client", "")
    show = ads.get("show_placeholders", True) if PLACEHOLDERS_OVERRIDE is None else PLACEHOLDERS_OVERRIDE
    if client and kind == "adsense":
        slot_id = ads.get(f"adsense_slot_{slot}", "")
        return (
            '<aside class="ad-slot ad-slot--live" aria-label="광고">'
            '<ins class="adsbygoogle" style="display:block" '
            f'data-ad-client="{esc(client)}" data-ad-slot="{esc(slot_id)}" '
            'data-ad-format="auto" data-full-width-responsive="true"></ins>'
            "</aside>"
        )
    if not show:
        return ""
    label = "AD" if kind != "coupang" else "제휴"
    return f'<aside class="ad-slot" aria-label="광고 영역"><span>{label}</span></aside>'


def coupang_box(cfg: dict, post: dict) -> str:
    ads = cfg["ads"]
    partner = ads.get("coupang_partner_id", "")
    items = post.get("_coupang") or []
    if partner and items:
        rows = "".join(
            f'<li><a href="{esc(it["url"])}" rel="sponsored noopener" target="_blank">{esc(it["name"])}</a>'
            f'<span>{esc(it.get("note", ""))}</span></li>'
            for it in items
        )
        return f'<section class="partner-box"><h2>관련 상품</h2><ul>{rows}</ul></section>'
    show = ads.get("show_placeholders", True) if PLACEHOLDERS_OVERRIDE is None else PLACEHOLDERS_OVERRIDE
    if not show:
        return ""
    return (
        '<section class="partner-box partner-box--empty" aria-label="제휴 상품 영역">'
        "<h2>제휴 상품 영역</h2>"
        "<p>쿠팡파트너스 승인 후 이 자리에 관련 상품 링크가 표시됩니다.</p>"
        "</section>"
    )


def head_common(cfg: dict, *, title: str, description: str, canonical: str,
                og_type: str = "website", image: str = "", published: str = "",
                modified: str = "", jsonld: dict | None = None, rss: bool = True) -> str:
    og_image = image if image.startswith("http") else f"{cfg['base_url']}{image}" if image else ""
    parts = [
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>{esc(title)}</title>",
        f'<meta name="description" content="{esc(description)}">',
        f'<link rel="canonical" href="{esc(canonical)}">',
        '<meta name="robots" content="index,follow,max-image-preview:large">',
        f'<meta name="author" content="{esc(cfg["author"])}">',
        f'<meta name="theme-color" content="#101418">',
        f'<link rel="icon" href="/assets/favicon.svg" type="image/svg+xml">',
        '<link rel="stylesheet" href="/assets/style.css">',
        f'<meta property="og:site_name" content="{esc(cfg["name"])}">',
        f'<meta property="og:locale" content="ko_KR">',
        f'<meta property="og:type" content="{og_type}">',
        f'<meta property="og:title" content="{esc(title)}">',
        f'<meta property="og:description" content="{esc(description)}">',
        f'<meta property="og:url" content="{esc(canonical)}">',
    ]
    if og_image:
        parts += [
            f'<meta property="og:image" content="{esc(og_image)}">',
            '<meta property="og:image:width" content="1200">',
            '<meta property="og:image:height" content="630">',
            f'<meta name="twitter:card" content="summary_large_image">',
            f'<meta name="twitter:image" content="{esc(og_image)}">',
        ]
    else:
        parts.append('<meta name="twitter:card" content="summary">')
    if published:
        parts.append(f'<meta property="article:published_time" content="{esc(published)}">')
    if modified:
        parts.append(f'<meta property="article:modified_time" content="{esc(modified)}">')
    if rss:
        parts.append(f'<link rel="alternate" type="application/rss+xml" title="{esc(cfg["name"])} RSS" href="/rss.xml">')
    if cfg["ads"].get("adsense_client"):
        parts.append(
            f'<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client={esc(cfg["ads"]["adsense_client"])}" crossorigin="anonymous"></script>'
        )
    if jsonld:
        parts.append('<script type="application/ld+json">' + json.dumps(jsonld, ensure_ascii=False) + "</script>")
    return "\n".join(parts)


def header_html(cfg: dict, active: str = "") -> str:
    nav = ['<a href="/"%s>홈</a>' % (' aria-current="page"' if active == "home" else "")]
    for cat in cfg["categories"]:
        cur = ' aria-current="page"' if active == cat["slug"] else ""
        nav.append(f'<a href="/category/{cat["slug"]}/"{cur}>{esc(cat["name"])}</a>')
    nav.append('<a href="/about/"%s>소개</a>' % (' aria-current="page"' if active == "about" else ""))
    return f"""<header class="site-header">
  <div class="wrap header-inner">
    <a class="brand" href="/"><span class="brand-mark">M</span><span class="brand-text">{esc(cfg["name"])}</span></a>
    <nav class="site-nav" aria-label="주요 메뉴">{''.join(nav)}</nav>
  </div>
</header>"""


def footer_html(cfg: dict) -> str:
    year = datetime.now(KST).year
    return f"""<footer class="site-footer">
  <div class="wrap">
    <div class="footer-top">
      <p class="footer-brand">{esc(cfg["name"])}</p>
      <p class="footer-tagline">{esc(cfg["tagline"])}</p>
    </div>
    <nav class="footer-nav" aria-label="바닥글 메뉴">
      <a href="/about/">소개</a><a href="/rss.xml">RSS</a><a href="/sitemap.xml">사이트맵</a>
    </nav>
    <p class="footer-note">본 사이트의 글은 공개된 공식 자료를 정리한 정보성 콘텐츠이며, 세법·제도·상품 조건은 달라질 수 있습니다. 실제 신청·신고 전에 관련 기관의 최신 공고를 확인하세요. 본 사이트는 광고 및 제휴 링크로 운영될 수 있습니다.</p>
    <p class="footer-copy">© {year} {esc(cfg["name"])}. All rights reserved.</p>
  </div>
</footer>"""


def shell(cfg: dict, *, head: str, body: str, active: str = "") -> str:
    return f"""<!doctype html>
<html lang="{cfg['language']}">
<head>
{head}
</head>
<body>
<a class="skip" href="#main">본문으로 건너뛰기</a>
{header_html(cfg, active)}
<main id="main">
{body}
</main>
{footer_html(cfg)}
</body>
</html>
"""


def card_html(cfg: dict, post: dict) -> str:
    img = post["image"]
    media = (
        f'<a class="card-media" href="/posts/{post["slug"]}/" tabindex="-1" aria-hidden="true">'
        f'<img src="{esc(img)}" alt="" loading="lazy" decoding="async" width="1200" height="630"></a>'
        if img else '<a class="card-media card-media--empty" href="/posts/%s/" tabindex="-1" aria-hidden="true"></a>' % post["slug"]
    )
    tags = ""
    return f"""<article class="card">
  {media}
  <div class="card-body">
    <a class="chip" href="/category/{post["category_slug"]}/">{esc(post["category"])}</a>
    <h3 class="card-title"><a href="/posts/{post["slug"]}/">{esc(post["title"])}</a></h3>
    <p class="card-desc">{esc(post["description"])}</p>
    <p class="card-meta"><time datetime="{post["date"]}">{post["date"].replace("-", ".")}</time><span>{post["minutes"]}분 읽기</span></p>
  </div>
</article>"""


def hero_html(post: dict) -> str:
    media = (
        f'<a class="hero-media" href="/posts/{post["slug"]}/" tabindex="-1" aria-hidden="true">'
        f'<img src="{esc(post["image"])}" alt="" loading="eager" decoding="async" width="1200" height="630"></a>'
        if post["image"] else ""
    )
    return f"""<section class="hero">
  {media}
  <div class="hero-body">
    <a class="chip" href="/category/{post["category_slug"]}/">{esc(post["category"])}</a>
    <h2 class="hero-title"><a href="/posts/{post["slug"]}/">{esc(post["title"])}</a></h2>
    <p class="hero-desc">{esc(post["description"])}</p>
    <p class="card-meta"><time datetime="{post["date"]}">{post["date"].replace("-", ".")}</time><span>{post["minutes"]}분 읽기</span></p>
  </div>
</section>"""


def render_index(cfg: dict, posts: list[dict], page: int = 1) -> tuple[str, str]:
    per = cfg["posts_per_page"]
    total_pages = max(1, (len(posts) + per - 1) // per)
    page = min(page, total_pages)
    start = (page - 1) * per
    chunk = posts[start:start + per]

    body_parts: list[str] = []
    if page == 1:
        if chunk:
            body_parts.append(hero_html(chunk[0]))
            rest = chunk[1:]
        else:
            rest = []
            body_parts.append('<section class="hero"><div class="hero-body"><h2 class="hero-title">첫 글이 곧 올라옵니다</h2></div></section>')
        body_parts.append(ad_slot(cfg, "top", "inline"))
        heading = "최신 글"
    else:
        rest = chunk
        heading = f"{page}페이지"

    if rest:
        docs = "\n".join(card_html(cfg, p) for p in rest)
        body_parts.append(f'<section class="latest"><h2 class="section-title">{heading}</h2><div class="grid">{docs}</div></section>')

    if page == 1 and cfg["categories"]:
        cats = "".join(
            f'<a class="cat-card" href="/category/{c["slug"]}/">'
            f'<strong>{esc(c["name"])}</strong><span>{esc(c["description"])}</span></a>'
            for c in cfg["categories"]
        )
        body_parts.append(f'<section class="cats"><h2 class="section-title">카테고리</h2><div class="cat-grid">{cats}</div></section>')

    if total_pages > 1:
        nav = []
        if page > 1:
            prev = "/" if page == 2 else f"/page/{page-1}/"
            nav.append(f'<a class="pg" href="{prev}">← 이전</a>')
        nav.append(f'<span class="pg pg--now">{page} / {total_pages}</span>')
        if page < total_pages:
            nav.append(f'<a class="pg" href="/page/{page+1}/">다음 →</a>')
        body_parts.append('<nav class="pager" aria-label="페이지">' + "".join(nav) + "</nav>")

    canonical = cfg["base_url"] + ("/" if page == 1 else f"/page/{page}/")
    title = cfg["name"] if page == 1 else f"{cfg['name']} — {page}페이지"
    jsonld = {
        "@context": "https://schema.org",
        "@type": "WebSite",
        "name": cfg["name"],
        "url": cfg["base_url"] + "/",
        "description": cfg["description"],
        "inLanguage": "ko-KR",
        "publisher": {"@type": "Organization", "name": cfg["author"]},
    }
    head = head_common(cfg, title=title, description=cfg["description"], canonical=canonical,
                       image="/assets/og-default.jpg", jsonld=jsonld)
    body = '<div class="wrap">' + "\n".join(body_parts) + "</div>"
    return shell(cfg, head=head, body=body, active="home"), canonical


def render_category(cfg: dict, cat: dict, posts: list[dict]) -> str:
    canonical = f"{cfg['base_url']}/category/{cat['slug']}/"
    desc = cat.get("description") or f"{cat['name']} 관련 글 모음"
    cards = "\n".join(card_html(cfg, p) for p in posts)
    body = f"""<section class="listing">
  <div class="wrap">
    <p class="eyebrow">카테고리</p>
    <h1 class="page-title">{esc(cat["name"])}</h1>
    <p class="page-desc">{esc(desc)}</p>
    <div class="grid">{cards or '<p class="empty">아직 글이 없습니다.</p>'}</div>
  </div>
</section>"""
    jsonld = {
        "@context": "https://schema.org",
        "@type": "CollectionPage",
        "name": cat["name"],
        "url": canonical,
        "description": desc,
        "inLanguage": "ko-KR",
    }
    head = head_common(cfg, title=f"{cat['name']} | {cfg['name']}", description=desc,
                       canonical=canonical, jsonld=jsonld)
    return shell(cfg, head=head, body=body, active=cat["slug"])


def render_post(cfg: dict, post: dict, all_posts: list[dict]) -> str:
    canonical = f"{cfg['base_url']}/posts/{post['slug']}/"
    # 본문에 광고 슬롯 삽입: 두 번째 h2 앞
    blocks = post["blocks"]
    h2_seen = 0
    html_parts: list[str] = []
    injected = False
    for b in blocks:
        if b["tag"] == "h2":
            h2_seen += 1
            if h2_seen == 2 and not injected:
                html_parts.append(ad_slot(cfg, "article", "adsense"))
                injected = True
        html_parts.append(b["html"])
    if not injected:
        html_parts.append(ad_slot(cfg, "article", "adsense"))
    body_html = "\n".join(html_parts)
    partner_html = coupang_box(cfg, post)

    toc_html = ""
    if len(post["toc"]) >= 3:
        items = "".join(f'<li><a href="#{t["id"]}">{esc(t["text"])}</a></li>' for t in post["toc"])
        toc_html = f'<nav class="toc" aria-label="목차"><p class="toc-title">목차</p><ol>{items}</ol></nav>'

    related = [p for p in all_posts if p["slug"] != post["slug"] and p["category_slug"] == post["category_slug"]][:3]
    if len(related) < 3:
        seen = {post["slug"]} | {r["slug"] for r in related}
        for p in all_posts:
            if len(related) >= 3:
                break
            if p["slug"] not in seen:
                related.append(p)
    related_html = ""
    if related:
        related_html = ('<section class="related"><div class="wrap"><h2 class="section-title">함께 읽으면 좋은 글</h2>'
                        '<div class="grid">' + "".join(card_html(cfg, p) for p in related) + "</div></div></section>")

    img_figure = ""
    if post["image"]:
        img_figure = (f'<figure class="post-hero"><img src="{esc(post["image"])}" alt="{esc(post["image_alt"])}" '
                      f'loading="eager" decoding="async" width="1200" height="630"></figure>')

    tags_html = ""
    if post["tags"]:
        tags_html = '<ul class="post-tags">' + "".join(f"<li>#{esc(t)}</li>" for t in post["tags"]) + "</ul>"

    body = f"""<article class="post">
  <div class="wrap post-wrap">
    <nav class="breadcrumb" aria-label="위치">
      <a href="/">홈</a><span>›</span><a href="/category/{post["category_slug"]}/">{esc(post["category"])}</a>
    </nav>
    <header class="post-header">
      <a class="chip" href="/category/{post["category_slug"]}/">{esc(post["category"])}</a>
      <h1 class="post-title">{esc(post["title"])}</h1>
      <p class="post-lede">{esc(post["description"])}</p>
      <p class="post-meta"><time datetime="{post["date"]}">{post["date"].replace("-", ".")}</time><span>{esc(cfg["author"])}</span><span>{post["minutes"]}분 읽기</span></p>
    </header>
    {img_figure}
    {toc_html}
    <div class="post-content">
{body_html}
    </div>
    {partner_html}
    {tags_html}
    <p class="post-disclaimer">이 글은 {post["date"].replace("-", ". ")}. 기준 공개 자료를 정리한 것입니다. 제도와 세법은 바뀔 수 있으니 신청·신고 전에 국세청(126)과 고향사랑e음 등 공식 채널에서 최신 내용을 확인하세요.</p>
  </div>
</article>
{related_html}"""

    jsonld = {
        "@context": "https://schema.org",
        "@type": "BlogPosting",
        "headline": post["title"],
        "description": post["description"],
        "datePublished": post["date"],
        "dateModified": post["updated"] or post["date"],
        "inLanguage": "ko-KR",
        "mainEntityOfPage": {"@type": "WebPage", "@id": canonical},
        "image": [f"{cfg['base_url']}{post['image']}"] if post["image"] else [],
        "author": {"@type": "Organization", "name": cfg["author"]},
        "publisher": {"@type": "Organization", "name": cfg["author"]},
        "articleSection": post["category"],
        "keywords": ", ".join(post["tags"]),
    }
    head = head_common(cfg, title=f"{post['title']} | {cfg['name']}", description=post["description"],
                       canonical=canonical, og_type="article", image=post["image"],
                       published=post["date"], modified=post["updated"], jsonld=jsonld)
    return shell(cfg, head=head, body=body, active=post["category_slug"])


def render_about(cfg: dict) -> str:
    canonical = f"{cfg['base_url']}/about/"
    body = f"""<section class="listing">
  <div class="wrap narrow">
    <p class="eyebrow">소개</p>
    <h1 class="page-title">{esc(cfg["name"])}는</h1>
    <div class="prose">
      <p>{esc(cfg["description"])}</p>
      <p>매일 아침 한 편, 생활에 바로 쓸 수 있는 돈 이야기를 정리합니다. 절세와 연말정산, 정부 지원금, 청약·경매 같은 재테크, 그리고 생활 속 제도 변화까지 — 뉴스에서 흩어져 보이는 정보를 한 번에 확인할 수 있게 요약하는 것이 목표입니다.</p>
      <h2>편집 원칙</h2>
      <ul>
        <li>행정안전부·국세청·금융위원회 등 공식 자료를 먼저 확인하고 씁니다.</li>
        <li>숫자와 조건은 표로 정리해 한눈에 비교할 수 있게 합니다.</li>
        <li>확인되지 않은 내용은 쓰지 않고, 바뀔 수 있는 제도는 기준일을 함께 적습니다.</li>
        <li>특정 개인이나 가족의 사생활, 재산, 소득에 관한 내용은 다루지 않습니다.</li>
      </ul>
      <h2>광고와 제휴</h2>
      <p>본 사이트는 구글 애드센스와 쿠팡파트너스 등 광고·제휴 프로그램으로 운영될 수 있습니다. 제휴 링크를 통해 구매가 이루어질 경우 사이트 운영에 일부 수익이 발생하지만, 글의 내용과 평가에는 영향을 주지 않습니다.</p>
      <h2>문의</h2>
      <p>정정이 필요한 내용은 GitHub 저장소의 이슈로 알려주세요. 확인 후 빠르게 반영하겠습니다.</p>
    </div>
  </div>
</section>"""
    head = head_common(cfg, title=f"소개 | {cfg['name']}", description=cfg["description"], canonical=canonical)
    return shell(cfg, head=head, body=body, active="about")


def render_404(cfg: dict) -> str:
    body = """<section class="listing"><div class="wrap narrow center">
  <p class="eyebrow">404</p>
  <h1 class="page-title">페이지를 찾을 수 없습니다</h1>
  <p class="page-desc">주소가 바뀌었거나 삭제된 글입니다.</p>
  <p><a class="btn" href="/">홈으로 돌아가기</a></p>
</div></section>"""
    head = head_common(cfg, title=f"페이지를 찾을 수 없습니다 | {cfg['name']}",
                       description="요청한 페이지가 없습니다.", canonical=cfg["base_url"] + "/404.html", rss=False)
    return shell(cfg, head=head, body=body)


# ---------------------------------------------------------------- 출력 ----

def write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def build() -> None:
    cfg = load_site()
    posts = load_posts(cfg)

    # 이전 빌드 산출물 정리(글 폴더만)
    if OUT_POSTS.exists():
        for child in OUT_POSTS.iterdir():
            if child.is_dir() and (child / "index.html").exists():
                shutil.rmtree(child)
    for stale in [ROOT / "category", ROOT / "page", ROOT / "about"]:
        if stale.exists():
            shutil.rmtree(stale)

    index, _ = render_index(cfg, posts, 1)
    write(ROOT / "index.html", index)

    per = cfg["posts_per_page"]
    total_pages = max(1, (len(posts) + per - 1) // per)
    for page in range(2, total_pages + 1):
        page_html, _ = render_index(cfg, posts, page)
        write(ROOT / "page" / str(page) / "index.html", page_html)

    for post in posts:
        write(ROOT / "posts" / post["slug"] / "index.html", render_post(cfg, post, posts))

    for cat in cfg["categories"]:
        cat_posts = [p for p in posts if p["category_slug"] == cat["slug"]]
        write(ROOT / "category" / cat["slug"] / "index.html", render_category(cfg, cat, cat_posts))

    write(ROOT / "about" / "index.html", render_about(cfg))
    write(ROOT / "404.html", render_404(cfg))
    write(ROOT / ".nojekyll", "")

    # sitemap — 빌드 시각 대신 최신 글 날짜를 써서, 새 글이 없으면 결과가 바뀌지 않게 한다
    latest = posts[0]["date"] if posts else datetime.now(KST).strftime("%Y-%m-%d")
    urls = [(cfg["base_url"] + "/", latest, "daily", "1.0")]
    for cat in cfg["categories"]:
        if any(p["category_slug"] == cat["slug"] for p in posts):
            urls.append((f"{cfg['base_url']}/category/{cat['slug']}/", latest, "weekly", "0.6"))
    for p in posts:
        urls.append((f"{cfg['base_url']}/posts/{p['slug']}/", p["updated"] or p["date"], "monthly", "0.9"))
    urls.append((cfg["base_url"] + "/about/", latest, "yearly", "0.3"))
    entries = "".join(
        f"<url><loc>{esc(u)}</loc><lastmod>{lm}</lastmod><changefreq>{f}</changefreq><priority>{pr}</priority></url>"
        for u, lm, f, pr in urls
    )
    write(ROOT / "sitemap.xml",
          '<?xml version="1.0" encoding="UTF-8"?>\n'
          '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + entries + "</urlset>\n")

    write(ROOT / "robots.txt",
          "User-agent: *\nAllow: /\n\nSitemap: %s/sitemap.xml\n" % cfg["base_url"])

    # rss — lastBuildDate 도 최신 글 날짜를 따른다
    if posts:
        now = datetime.strptime(posts[0]["date"], "%Y-%m-%d").strftime("%a, %d %b %Y 09:00:00 +0900")
    else:
        now = datetime.now(KST).strftime("%a, %d %b %Y %H:%M:%S +0900")
    items = []
    for p in posts[:20]:
        link = f"{cfg['base_url']}/posts/{p['slug']}/"
        pub = datetime.strptime(p["date"], "%Y-%m-%d").strftime("%a, %d %b %Y 09:00:00 +0900")
        items.append(
            "<item>"
            f"<title>{esc(p['title'])}</title>"
            f"<link>{esc(link)}</link>"
            f"<guid isPermaLink=\"true\">{esc(link)}</guid>"
            f"<pubDate>{pub}</pubDate>"
            f"<category>{esc(p['category'])}</category>"
            f"<description>{esc(p['description'])}</description>"
            "</item>"
        )
    write(ROOT / "rss.xml",
          '<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0"><channel>'
          f"<title>{esc(cfg['name'])}</title>"
          f"<link>{esc(cfg['base_url'])}/</link>"
          f"<description>{esc(cfg['description'])}</description>"
          "<language>ko-KR</language>"
          f"<lastBuildDate>{now}</lastBuildDate>"
          + "".join(items) + "</channel></rss>\n")

    print(f"빌드 완료: 글 {len(posts)}편 · 페이지 {total_pages} · 카테고리 {len(cfg['categories'])}")


if __name__ == "__main__":
    if "--placeholders" in sys.argv:
        PLACEHOLDERS_OVERRIDE = True
    build()
