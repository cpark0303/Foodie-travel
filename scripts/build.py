#!/usr/bin/env python3
"""
미식여정 (Foodie Travel) — Zero-Dependency Static Site Generator
Uses Python 3 standard library only so Cloudflare Pages builds instantly with:
    python3 scripts/build.py
"""

from __future__ import annotations

import argparse
import datetime
import functools
import html
import http.server
import json
import math
import os
import re
import shutil
import socketserver
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
CONTENT_DIR = ROOT_DIR / "content" / "posts"
STATIC_DIR = ROOT_DIR / "static"
DIST_DIR = ROOT_DIR / "dist"
CONFIG_PATH = ROOT_DIR / "config.json"

LEAFLET_CSS = "https://unpkg.com/leaflet@1.9.4/dist/leaflet.css"
LEAFLET_JS = "https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"
PRETENDARD_CSS = (
    "https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/"
    "dist/web/variable/pretendardvariable-dynamic-subset.min.css"
)


# ---------------------------------------------------------------------------
# Minimal YAML Frontmatter Parser (stdlib only)
# ---------------------------------------------------------------------------
def _parse_scalar(val: str) -> Any:
    val = val.strip()
    if val == "" or val.lower() in ("null", "~", "none"):
        return None
    if val.lower() == "true":
        return True
    if val.lower() == "false":
        return False
    if (val.startswith('"') and val.endswith('"')) or (
        val.startswith("'") and val.endswith("'")
    ):
        return val[1:-1]
    if val.startswith("[") and val.endswith("]"):
        inner = val[1:-1].strip()
        if not inner:
            return []
        return [_parse_scalar(part) for part in inner.split(",")]
    if re.fullmatch(r"-?\d+", val):
        return int(val)
    if re.fullmatch(r"-?\d+\.\d+", val):
        return float(val)
    return val


def parse_frontmatter(raw_text: str) -> tuple[dict[str, Any], str]:
    text = raw_text.lstrip("\ufeff")
    if not text.startswith("---"):
        return {}, text

    match = re.match(r"^---\s*\r?\n(.*?)\r?\n---\s*(?:\r?\n|$)", text, re.DOTALL)
    if not match:
        return {}, text

    fm_block = match.group(1)
    body = text[match.end() :]
    meta: dict[str, Any] = {}
    current_list_key: str | None = None

    for line in fm_block.splitlines():
        if not line.strip() or line.strip().startswith("#"):
            continue
        list_match = re.match(r"^\s*-\s+(.*)$", line)
        if list_match and current_list_key:
            meta[current_list_key].append(_parse_scalar(list_match.group(1)))
            continue

        kv_match = re.match(r"^([A-Za-z0-9_-]+)\s*:\s*(.*)$", line)
        if kv_match:
            key = kv_match.group(1).strip()
            raw_val = kv_match.group(2).strip()
            if raw_val == "":
                meta[key] = []
                current_list_key = key
            else:
                meta[key] = _parse_scalar(raw_val)
                current_list_key = None

    return meta, body.strip()


# ---------------------------------------------------------------------------
# Lightweight Markdown -> Semantic HTML Renderer (stdlib only)
# ---------------------------------------------------------------------------
def _render_inline(text: str) -> str:
    code_placeholders: list[str] = []

    def stash_code(m: re.Match[str]) -> str:
        code_placeholders.append(f"<code>{html.escape(m.group(1))}</code>")
        return f"\x00CODE{len(code_placeholders) - 1}\x00"

    text = re.sub(r"`([^`]+)`", stash_code, text)
    text = html.escape(text)

    # Images inline
    text = re.sub(
        r"!\[([^\]]*)\]\(([^)\s]+)\)",
        lambda m: f'<img src="{m.group(2)}" alt="{m.group(1)}" loading="lazy" />',
        text,
    )
    # Links
    text = re.sub(
        r"\[([^\]]+)\]\(([^)\s]+)\)",
        lambda m: (
            f'<a href="{m.group(2)}"'
            + (
                ' target="_blank" rel="noopener noreferrer"'
                if m.group(2).startswith(("http://", "https://"))
                else ""
            )
            + f">{m.group(1)}</a>"
        ),
        text,
    )
    # Bold, Italic, Strikethrough
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"__([^_]+)__", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", text)
    text = re.sub(r"~~([^~]+)~~", r"<del>\1</del>", text)

    for idx, snippet in enumerate(code_placeholders):
        text = text.replace(f"\x00CODE{idx}\x00", snippet)
    return text


def render_markdown(md: str) -> str:
    lines = md.splitlines()
    out: list[str] = []
    i = 0
    n = len(lines)

    while i < n:
        line = lines[i]
        stripped = line.strip()

        if not stripped:
            i += 1
            continue

        # Fenced code block
        if stripped.startswith("```"):
            lang = stripped[3:].strip()
            code_lines: list[str] = []
            i += 1
            while i < n and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            i += 1
            lang_attr = f' class="language-{html.escape(lang)}"' if lang else ""
            out.append(f"<pre><code{lang_attr}>{html.escape(chr(10).join(code_lines))}</code></pre>")
            continue

        # Horizontal rule
        if re.fullmatch(r"(-{3,}|\*{3,}|_{3,})", stripped):
            out.append("<hr />")
            i += 1
            continue

        # Headings
        heading_match = re.match(r"^(#{1,6})\s+(.*)$", stripped)
        if heading_match:
            level = len(heading_match.group(1))
            content = _render_inline(heading_match.group(2).strip())
            out.append(f"<h{level}>{content}</h{level}>")
            i += 1
            continue

        # Standalone image -> <figure> with optional <figcaption>
        img_match = re.fullmatch(r"!\[([^\]]*)\]\(([^)\s]+)\)", stripped)
        if img_match:
            alt_raw = img_match.group(1).strip()
            src_raw = img_match.group(2).strip()
            alt_esc = html.escape(alt_raw)
            src_esc = html.escape(src_raw)
            cap = f"<figcaption>{alt_esc}</figcaption>" if alt_raw else ""
            out.append(
                f'<figure><img src="{src_esc}" alt="{alt_esc}" loading="lazy" />{cap}</figure>'
            )
            i += 1
            continue

        # Blockquote
        if stripped.startswith(">"):
            quote_lines: list[str] = []
            while i < n and lines[i].strip().startswith(">"):
                quote_lines.append(re.sub(r"^>\s?", "", lines[i].strip()))
                i += 1
            quote_html = render_markdown("\n".join(quote_lines))
            out.append(f"<blockquote>{quote_html}</blockquote>")
            continue

        # Markdown Table
        if (
            "|" in stripped
            and i + 1 < n
            and re.fullmatch(r"\|?[\s:-]+\|[\s|:-]*", lines[i + 1].strip())
        ):
            headers = [c.strip() for c in stripped.strip("|").split("|")]
            i += 2
            rows: list[list[str]] = []
            while i < n and "|" in lines[i].strip():
                rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            thead = "".join(f"<th>{_render_inline(h)}</th>" for h in headers)
            tbody_rows = []
            for row in rows:
                cells = "".join(f"<td>{_render_inline(c)}</td>" for c in row)
                tbody_rows.append(f"<tr>{cells}</tr>")
            out.append(f"<table><thead><tr>{thead}</tr></thead><tbody>{''.join(tbody_rows)}</tbody></table>")
            continue

        # Unordered list
        if re.match(r"^[-*+]\s+", stripped):
            items: list[str] = []
            while i < n and re.match(r"^[-*+]\s+", lines[i].strip()):
                item_text = re.sub(r"^[-*+]\s+", "", lines[i].strip())
                items.append(f"<li>{_render_inline(item_text)}</li>")
                i += 1
            out.append(f"<ul>{''.join(items)}</ul>")
            continue

        # Ordered list
        if re.match(r"^\d+\.\s+", stripped):
            items = []
            while i < n and re.match(r"^\d+\.\s+", lines[i].strip()):
                item_text = re.sub(r"^\d+\.\s+", "", lines[i].strip())
                items.append(f"<li>{_render_inline(item_text)}</li>")
                i += 1
            out.append(f"<ol>{''.join(items)}</ol>")
            continue

        # Paragraph
        para_lines: list[str] = []
        while (
            i < n
            and lines[i].strip()
            and not lines[i].strip().startswith(("#", ">", "```"))
            and not re.match(r"^[-*+]\s+", lines[i].strip())
            and not re.match(r"^\d+\.\s+", lines[i].strip())
            and not re.fullmatch(r"(-{3,}|\*{3,}|_{3,})", lines[i].strip())
            and not re.fullmatch(r"!\[([^\]]*)\]\(([^)\s]+)\)", lines[i].strip())
        ):
            para_lines.append(lines[i].strip())
            i += 1
        out.append(f"<p>{_render_inline(' '.join(para_lines))}</p>")

    return "\n".join(out)


def strip_markdown(md: str) -> str:
    text = re.sub(r"!\[[^\]]*\]\([^)]+\)", "", md)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"[#>*_`~-]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def estimate_reading_minutes(md: str) -> int:
    plain = strip_markdown(md)
    # Korean average ~450 chars/min
    return max(1, math.ceil(len(plain) / 450))


# ---------------------------------------------------------------------------
# UI Component Renderers
# ---------------------------------------------------------------------------
_STAR_PATH = (
    "M12 2.25l2.92 5.92 6.53.95-4.72 4.6 1.11 6.5L12 17.15l-5.84 3.07 "
    "1.11-6.5-4.72-4.6 6.53-.95L12 2.25z"
)


def render_stars_svg(rating: float, uid: str, large: bool = False) -> str:
    clamped = max(0.0, min(5.0, float(rating)))
    stars_html: list[str] = []
    for idx in range(5):
        fill_ratio = max(0.0, min(1.0, clamped - idx))
        pct = round(fill_ratio * 100)
        grad_id = f"star-{uid}-{idx}"
        stars_html.append(
            f'<svg class="star-rating__icon" viewBox="0 0 24 24" aria-hidden="true">'
            f"<defs>"
            f'<linearGradient id="{grad_id}" x1="0%" y1="0%" x2="100%" y2="0%">'
            f'<stop offset="{pct}%" stop-color="#f59e0b"/>'
            f'<stop offset="{pct}%" stop-color="#e4e4e7"/>'
            f"</linearGradient>"
            f"</defs>"
            f'<path d="{_STAR_PATH}" fill="url(#{grad_id})"/>'
            f"</svg>"
        )
    lg_cls = " star-rating--lg" if large else ""
    max_part = '<span class="star-rating__max">/ 5.0</span>' if large else ""
    return (
        f'<div class="star-rating{lg_cls}" aria-label="별점 5점 만점에 {clamped:.1f}점">'
        f'<span class="star-rating__stars">{"".join(stars_html)}</span>'
        f'<span class="star-rating__score">{clamped:.1f}</span>{max_part}'
        f"</div>"
    )


def category_badge_class(category: str) -> str:
    if category == "맛집":
        return "badge--food"
    if category == "카페":
        return "badge--cafe"
    if category == "명소":
        return "badge--spot"
    return "badge--travel"


def format_date_kr(date_str: str) -> str:
    try:
        dt = datetime.date.fromisoformat(date_str[:10])
        return f"{dt.year}.{dt.month:02d}.{dt.day:02d}"
    except ValueError:
        return date_str


# ---------------------------------------------------------------------------
# Base Layout Template
# ---------------------------------------------------------------------------
def render_layout(
    config: dict[str, Any],
    *,
    page_title: str,
    description: str,
    active_nav: str,
    body_html: str,
    extra_head: str = "",
    extra_scripts: str = "",
    og_image: str = "",
    show_progress: bool = False,
) -> str:
    site_title = html.escape(config["title"])
    site_title_en = html.escape(config.get("title_en", ""))
    full_title = f"{html.escape(page_title)} — {site_title}" if page_title else f"{site_title} — {site_title_en}"
    desc_esc = html.escape(description)
    og_img_tag = (
        f'<meta property="og:image" content="{html.escape(config["base_url"].rstrip("/") + og_image)}" />'
        if og_image
        else ""
    )
    progress_html = '<div class="reading-progress" id="reading-progress"></div>' if show_progress else ""
    year = datetime.date.today().year

    nav_home_cls = " is-active" if active_nav == "home" else ""
    nav_map_cls = " is-active" if active_nav == "map" else ""

    return f"""<!DOCTYPE html>
<html lang="ko">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{full_title}</title>
  <meta name="description" content="{desc_esc}" />
  <meta property="og:title" content="{full_title}" />
  <meta property="og:description" content="{desc_esc}" />
  <meta property="og:type" content="website" />
  {og_img_tag}
  <link rel="icon" type="image/svg+xml" href="/assets/favicon.svg" />
  <link rel="preconnect" href="https://cdn.jsdelivr.net" crossorigin />
  <link rel="stylesheet" href="{PRETENDARD_CSS}" />
  <link rel="stylesheet" href="/assets/css/style.css" />
  {extra_head}
</head>
<body>
  {progress_html}
  <header class="site-header">
    <div class="container site-header__inner">
      <a class="site-brand" href="/">
        <span class="site-brand__dot" aria-hidden="true"></span>
        <span class="site-brand__title">{site_title}</span>
        <span class="site-brand__sub">{site_title_en}</span>
      </a>
      <nav class="site-nav" aria-label="주 메뉴">
        <a class="site-nav__link{nav_home_cls}" href="/">
          <svg class="site-nav__icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/></svg>
          <span>기록</span>
        </a>
        <a class="site-nav__link{nav_map_cls}" href="/map/">
          <svg class="site-nav__icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 10c0 7-9 13-9 13s-9-6-9-13a9 9 0 0 1 18 0z"/><circle cx="12" cy="10" r="3"/></svg>
          <span>맛집 지도</span>
        </a>
      </nav>
    </div>
  </header>

  <main>
    {body_html}
  </main>

  <footer class="site-footer">
    <div class="container site-footer__inner">
      <span>&copy; {year} {site_title} · {html.escape(config.get("author", ""))}</span>
      <div class="site-footer__links">
        <a href="/">글 목록</a>
        <a href="/map/">여행 지도</a>
        <a href="{html.escape(config.get("github_url", "#"))}" target="_blank" rel="noopener noreferrer">GitHub</a>
      </div>
    </div>
  </footer>

  <script src="/assets/js/main.js" defer></script>
  {extra_scripts}
</body>
</html>
"""


# ---------------------------------------------------------------------------
# Page Builders
# ---------------------------------------------------------------------------
def build_home_page(config: dict[str, Any], posts: list[dict[str, Any]]) -> str:
    categories = ["맛집", "카페", "명소", "여행기"]
    present_cats = [c for c in categories if any(p["category"] == c for p in posts)]
    for p in posts:
        if p["category"] not in present_cats:
            present_cats.append(p["category"])

    cities: list[str] = []
    for p in posts:
        c = p.get("city")
        if c and c not in cities:
            cities.append(c)

    cat_pills = ['<button class="pill-btn is-active" type="button" data-filter-category="all">전체</button>']
    for cat in present_cats:
        cat_pills.append(
            f'<button class="pill-btn" type="button" data-filter-category="{html.escape(cat)}">{html.escape(cat)}</button>'
        )

    city_pills = []
    if cities:
        city_pills.append('<span class="filter-divider" aria-hidden="true"></span>')
        city_pills.append(
            '<button class="pill-btn pill-btn--city is-active" type="button" data-filter-city="all">모든 지역</button>'
        )
        for city in cities:
            city_pills.append(
                f'<button class="pill-btn pill-btn--city" type="button" data-filter-city="{html.escape(city)}">{html.escape(city)}</button>'
            )

    cards_html: list[str] = []
    for post in posts:
        slug = post["slug"]
        title_esc = html.escape(post["title"])
        excerpt_esc = html.escape(post["summary"])
        cat_esc = html.escape(post["category"])
        city_esc = html.escape(post.get("city", ""))
        place_esc = html.escape(post.get("place") or post.get("city") or "")
        date_disp = format_date_kr(post["date"])
        cover = post.get("cover", "")
        rating = post.get("rating")

        if cover:
            media_inner = f'<img class="post-card__img" src="{html.escape(cover)}" alt="{title_esc}" loading="lazy" />'
        else:
            media_inner = '<div class="post-card__placeholder">No Photo</div>'

        rating_badge = ""
        if rating is not None:
            rating_badge = (
                f'<div class="post-card__rating-badge" aria-label="별점 {float(rating):.1f}">'
                f'<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="{_STAR_PATH}"/></svg>'
                f"<span>{float(rating):.1f}</span>"
                f"</div>"
            )

        footer_left = (
            render_stars_svg(float(rating), f"card-{slug}", large=False)
            if rating is not None
            else f'<span class="post-card__place">{place_esc}</span>'
        )

        search_blob = " ".join(
            [
                post["title"],
                post["summary"],
                post["category"],
                post.get("city", ""),
                post.get("place", ""),
                post.get("verdict", ""),
                " ".join(post.get("tags", [])),
            ]
        )

        city_badge = f'<span class="badge badge--city">{city_esc}</span>' if city_esc else ""

        cards_html.append(
            f"""
      <article class="post-card"
        data-category="{cat_esc}"
        data-city="{city_esc}"
        data-search="{html.escape(search_blob)}">
        <a class="post-card__link" href="{html.escape(post['url'])}">
          <div class="post-card__media">
            {media_inner}
            {rating_badge}
          </div>
          <div class="post-card__body">
            <div class="post-card__top-meta">
              <span class="badge {category_badge_class(post['category'])}">{cat_esc}</span>
              {city_badge}
            </div>
            <h2 class="post-card__title">{title_esc}</h2>
            <p class="post-card__excerpt">{excerpt_esc}</p>
            <div class="post-card__footer">
              {footer_left}
              <time datetime="{html.escape(post['date'])}">{date_disp}</time>
            </div>
          </div>
        </a>
      </article>"""
        )

    body = f"""
    <section class="hero">
      <div class="container">
        <div class="hero__eyebrow">Food &amp; Travel Journal</div>
        <h1 class="hero__title">{html.escape(config['title'])}</h1>
        <p class="hero__desc">{html.escape(config['subtitle'])}</p>
      </div>
    </section>

    <section class="posts-section">
      <div class="container">
        <div class="toolbar">
          <div class="filter-groups" role="group" aria-label="카테고리 및 지역 필터">
            {"".join(cat_pills)}
            {"".join(city_pills)}
          </div>
          <div class="search-box">
            <svg class="search-box__icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>
            <input id="post-search" class="search-box__input" type="search" placeholder="맛집, 도시, 메뉴 검색..." aria-label="포스트 검색" />
          </div>
        </div>

        <div class="posts-meta-bar">
          <span id="posts-count">총 {len(posts)}개의 기록</span>
          <a href="/map/" style="color: var(--accent); font-weight: 600;">지도에서 한눈에 보기 &rarr;</a>
        </div>

        <div class="posts-grid" id="posts-grid">
          {"".join(cards_html)}
        </div>

        <div class="empty-state is-hidden" id="posts-empty">
          검색 조건에 맞는 기록이 없습니다. 다른 키워드나 지역을 선택해 보세요.
        </div>
      </div>
    </section>
    """

    return render_layout(
        config,
        page_title="",
        description=config["description"],
        active_nav="home",
        body_html=body,
        og_image=posts[0].get("cover", "") if posts else "",
    )


def build_post_page(
    config: dict[str, Any],
    post: dict[str, Any],
    prev_post: dict[str, Any] | None,
    next_post: dict[str, Any] | None,
) -> str:
    slug = post["slug"]
    title_esc = html.escape(post["title"])
    cat_esc = html.escape(post["category"])
    city_esc = html.escape(post.get("city", ""))
    date_disp = format_date_kr(post["date"])
    rating = post.get("rating")
    has_coords = post.get("lat") is not None and post.get("lng") is not None

    cover_html = ""
    if post.get("cover"):
        cover_html = f"""
        <figure class="article-hero-img">
          <img src="{html.escape(post['cover'])}" alt="{title_esc}" />
        </figure>"""

    # Place & Star Rating Card
    place_card_html = ""
    if post.get("place") or rating is not None or has_coords:
        place_name = html.escape(post.get("place") or post["title"])
        verdict_html = (
            f'<p class="place-card__verdict">{html.escape(post["verdict"])}</p>'
            if post.get("verdict")
            else ""
        )
        is_food = post["category"] in ("맛집", "카페")
        rating_label = "맛 평가" if is_food else "방문 만족도"
        menu_label = "추천 메뉴" if is_food else "핵심 포인트"
        price_label = "가격대" if is_food else "입장료 · 비용"

        rating_box = ""
        if rating is not None:
            rating_box = f"""
            <div class="place-card__rating-box">
              <span class="place-card__rating-label">{rating_label}</span>
              {render_stars_svg(float(rating), f"detail-{slug}", large=True)}
            </div>"""

        detail_rows: list[str] = []
        if post.get("city"):
            detail_rows.append(
                f'<div class="place-card__row"><dt class="place-card__dt">지역</dt><dd class="place-card__dd">{city_esc}</dd></div>'
            )
        if post.get("price"):
            detail_rows.append(
                f'<div class="place-card__row"><dt class="place-card__dt">{price_label}</dt><dd class="place-card__dd">{html.escape(str(post["price"]))}</dd></div>'
            )
        if post.get("menu"):
            detail_rows.append(
                f'<div class="place-card__row place-card__row--full"><dt class="place-card__dt">{menu_label}</dt><dd class="place-card__dd">{html.escape(str(post["menu"]))}</dd></div>'
            )
        if post.get("address"):
            detail_rows.append(
                f'<div class="place-card__row place-card__row--full"><dt class="place-card__dt">주소</dt><dd class="place-card__dd">{html.escape(str(post["address"]))}</dd></div>'
            )

        actions: list[str] = []
        mini_map_html = ""
        if has_coords:
            lat = post["lat"]
            lng = post["lng"]
            actions.append(
                f'<a class="btn-outline" href="/map/?place={html.escape(slug)}">블로그 지도에서 보기 &rarr;</a>'
            )
            actions.append(
                f'<a class="btn-outline" href="https://www.openstreetmap.org/?mlat={lat}&amp;mlon={lng}#map=17/{lat}/{lng}" target="_blank" rel="noopener noreferrer">OpenStreetMap 열기</a>'
            )
            actions.append(
                f'<a class="btn-outline" href="https://www.google.com/maps/search/?api=1&amp;query={lat},{lng}" target="_blank" rel="noopener noreferrer">Google 지도 열기</a>'
            )
            mini_map_html = '<div class="mini-map-wrap"><div id="mini-map" class="mini-map" aria-label="방문 장소 미니 지도"></div></div>'

        place_card_html = f"""
        <section class="place-card" aria-label="방문 장소 및 맛평가 정보">
          <div class="place-card__top">
            <div>
              <h2 class="place-card__name">{place_name}</h2>
              {verdict_html}
            </div>
            {rating_box}
          </div>
          <dl class="place-card__details">
            {"".join(detail_rows)}
          </dl>
          {mini_map_html}
          {f'<div class="place-card__actions">{"".join(actions)}</div>' if actions else ''}
        </section>"""

    tags_html = ""
    if post.get("tags"):
        chips = "".join(
            f'<span class="tag-chip">#{html.escape(str(t))}</span>' for t in post["tags"]
        )
        tags_html = f'<div class="article-tags">{chips}</div>'

    nav_cards: list[str] = []
    if prev_post:
        nav_cards.append(
            f"""<a class="post-nav__card" href="{html.escape(prev_post['url'])}">
              <span class="post-nav__label">&larr; 이전 글</span>
              <span class="post-nav__title">{html.escape(prev_post['title'])}</span>
            </a>"""
        )
    else:
        nav_cards.append("<div></div>")

    if next_post:
        nav_cards.append(
            f"""<a class="post-nav__card post-nav__card--next" href="{html.escape(next_post['url'])}">
              <span class="post-nav__label">다음 글 &rarr;</span>
              <span class="post-nav__title">{html.escape(next_post['title'])}</span>
            </a>"""
        )

    extra_head = ""
    extra_scripts = ""
    if has_coords:
        extra_head = f'<link rel="stylesheet" href="{LEAFLET_CSS}" />'
        place_label_js = json.dumps(post.get("place") or post["title"], ensure_ascii=False)
        extra_scripts = f"""
  <script src="{LEAFLET_JS}"></script>
  <script>
    (function () {{
      var el = document.getElementById("mini-map");
      if (!el || typeof L === "undefined") return;
      var lat = {post['lat']}, lng = {post['lng']};
      var m = L.map(el, {{ center: [lat, lng], zoom: 16, scrollWheelZoom: false }});
      L.tileLayer("https://tile.openstreetmap.org/{{z}}/{{x}}/{{y}}.png", {{
        attribution: '&copy; OpenStreetMap contributors',
        maxZoom: 19
      }}).addTo(m);
      L.marker([lat, lng]).addTo(m).bindPopup({place_label_js}).openPopup();
    }})();
  </script>"""

    city_badge = f'<span class="badge badge--city">{city_esc}</span>' if city_esc else ""

    body = f"""
    <article class="article-wrap">
      <div class="container container--reading">
        <a class="back-link" href="/">&larr; 모든 기록으로 돌아가기</a>

        <header class="article-header">
          <div class="article-header__badges">
            <span class="badge {category_badge_class(post['category'])}">{cat_esc}</span>
            {city_badge}
          </div>
          <h1 class="article-header__title">{title_esc}</h1>
          <div class="article-header__meta">
            <time datetime="{html.escape(post['date'])}">{date_disp}</time>
            <span>&middot;</span>
            <span>읽는 시간 약 {post['reading_minutes']}분</span>
            {f'<span>&middot;</span><span>{html.escape(post["place"])}</span>' if post.get("place") else ""}
          </div>
        </header>

        {cover_html}
        {place_card_html}

        <div class="prose">
          {post['html']}
        </div>

        {tags_html}

        <nav class="post-nav" aria-label="이전 글 및 다음 글">
          {"".join(nav_cards)}
        </nav>
      </div>
    </article>
    """

    return render_layout(
        config,
        page_title=post["title"],
        description=post["summary"],
        active_nav="home",
        body_html=body,
        extra_head=extra_head,
        extra_scripts=extra_scripts,
        og_image=post.get("cover", ""),
        show_progress=True,
    )


def build_map_page(config: dict[str, Any], places: list[dict[str, Any]]) -> str:
    cities: list[str] = []
    categories: list[str] = []
    for p in places:
        if p.get("city") and p["city"] not in cities:
            cities.append(p["city"])
        if p.get("category") and p["category"] not in categories:
            categories.append(p["category"])

    city_btns = [
        '<button class="pill-btn pill-btn--city is-active" type="button" data-map-city="all">모든 지역</button>'
    ]
    for c in cities:
        city_btns.append(
            f'<button class="pill-btn pill-btn--city" type="button" data-map-city="{html.escape(c)}">{html.escape(c)}</button>'
        )

    cat_btns = [
        '<span class="filter-divider" aria-hidden="true"></span>',
        '<button class="pill-btn is-active" type="button" data-map-category="all">전체</button>',
    ]
    for cat in categories:
        cat_btns.append(
            f'<button class="pill-btn" type="button" data-map-category="{html.escape(cat)}">{html.escape(cat)}</button>'
        )

    places_json = json.dumps(places, ensure_ascii=False)
    default_map_json = json.dumps(config.get("default_map", {"lat": 34.68, "lng": 135.5023, "zoom": 13}))

    body = f"""
    <section class="map-page">
      <div class="map-toolbar">
        <div class="container map-toolbar__inner">
          <div class="map-toolbar__filters" role="group" aria-label="지도 필터">
            {"".join(city_btns)}
            {"".join(cat_btns)}
          </div>
          <div class="map-toolbar__right">
            <span class="map-count" id="map-count">{len(places)}곳의 장소</span>
            <button class="tile-toggle" id="tile-toggle" type="button">선명한 OSM 지도 보기</button>
          </div>
        </div>
      </div>

      <div class="map-layout">
        <aside class="map-sidebar" aria-label="방문 장소 목록">
          <div class="place-list" id="place-list"></div>
        </aside>
        <div class="map-canvas-wrap">
          <div id="travel-map" aria-label="방문 장소 인터랙티브 지도"></div>
        </div>
      </div>
    </section>
    """

    extra_head = f'<link rel="stylesheet" href="{LEAFLET_CSS}" />'
    extra_scripts = f"""
  <script>
    window.FOODIE_PLACES = {places_json};
    window.FOODIE_MAP_DEFAULT = {default_map_json};
  </script>
  <script src="{LEAFLET_JS}"></script>
  <script src="/assets/js/map.js"></script>"""

    return render_layout(
        config,
        page_title="맛집 & 여행 지도",
        description="오사카를 비롯한 여행지의 맛집, 카페, 산책 스팟을 Leaflet + OpenStreetMap 지도에서 핀으로 확인하세요.",
        active_nav="map",
        body_html=body,
        extra_head=extra_head,
        extra_scripts=extra_scripts,
    )


def build_write_page(config: dict[str, Any]) -> str:
    body = """
    <section class="write-wrap">
      <div class="container container--reading">
        <!-- 1. PIN Lock Screen -->
        <div class="write-card write-lock" id="write-lock">
          <div class="write-lock__icon" aria-hidden="true">
            <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="11" width="18" height="11" rx="2" ry="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/></svg>
          </div>
          <h1 class="write-lock__title">모바일 빠른 글쓰기</h1>
          <p class="write-lock__desc">맛집·카페는 물론 관광지·명소 방문 기록도<br/>사진·별점·GPS 위치로 30초 만에 블로그에 올립니다.</p>
          <div class="write-alert write-alert--error is-hidden" id="pin-error"></div>
          <form id="pin-form">
            <input id="pin-input" class="write-input" type="password" inputmode="numeric" autocomplete="current-password" placeholder="비밀번호(PIN) 입력" required />
            <label class="write-check">
              <input type="checkbox" id="pin-remember" checked />
              <span>이 핸드폰에 로그인 기억하기</span>
            </label>
            <button type="submit" id="pin-submit" class="write-btn-primary">잠금 해제</button>
          </form>
        </div>

        <!-- 2. Mobile Post Editor -->
        <div class="write-card is-hidden" id="write-editor">
          <div class="write-header">
            <div>
              <h1 class="write-header__title">새 맛집·여행 기록 올리기</h1>
              <p class="write-header__sub">사진은 폰에서 1200px WebP(80%)로 자동 압축됩니다</p>
            </div>
            <button type="button" id="write-logout" class="pill-btn">잠금</button>
          </div>

          <!-- Success Panel -->
          <div class="write-success is-hidden" id="publish-success">
            <div class="write-success__icon" aria-hidden="true">&#10003;</div>
            <h2 style="margin:0 0 8px;font-size:1.3rem;">블로그 발행 요청 완료!</h2>
            <p id="success-countdown" style="margin:0;color:var(--ink-secondary);font-size:0.92rem;"></p>
            <div class="write-success__actions">
              <a id="success-post-link" class="btn-outline" href="/">올린 글 보러가기 &rarr;</a>
              <a id="success-map-link" class="btn-outline" href="/map/">지도 핀 확인하기</a>
              <button type="button" id="new-post-btn" class="pill-btn is-active">새 글 또 쓰기</button>
            </div>
          </div>

          <form id="post-form">
            <!-- Photos -->
            <div class="write-field">
              <label class="write-label">사진 선택 / 촬영 <span class="write-label__opt">(최대 10장 · 첫 사진이 대표 커버)</span></label>
              <label class="write-upload-drop" for="photo-input">
                <span class="write-upload-drop__title">📷 갤러리에서 사진 선택 (또는 바로 촬영)</span>
                <span class="write-upload-drop__sub">가로 최대 1200px WebP 80% 자동 압축 · 해외 데이터 절약</span>
                <input id="photo-input" type="file" accept="image/*" multiple style="display:none;" />
              </label>
              <div id="photo-stats" class="write-photo-stats is-hidden"></div>
              <div id="photo-grid" class="write-photo-grid"></div>
            </div>

            <!-- Category -->
            <div class="write-field">
              <label class="write-label">기록 유형 (카테고리)</label>
              <div class="write-pills">
                <button type="button" class="pill-btn is-active" data-write-cat="맛집">🍽️ 맛집</button>
                <button type="button" class="pill-btn" data-write-cat="카페">☕ 카페</button>
                <button type="button" class="pill-btn" data-write-cat="명소">📍 명소 · 장소</button>
                <button type="button" class="pill-btn" data-write-cat="여행기">✈️ 여행기</button>
              </div>
            </div>

            <!-- Star Rating -->
            <div class="write-field" id="rating-section">
              <div class="write-label-row">
                <label class="write-label" id="rating-label">맛 평가 (별점)</label>
                <label class="write-toggle-inline">
                  <input type="checkbox" id="rating-enabled" checked />
                  <span>별점 표시</span>
                </label>
              </div>
              <div class="write-rating-box" id="rating-box-inner">
                <div class="write-rating-top">
                  <div class="write-stars-row" id="rating-stars"></div>
                  <span class="write-rating-score" id="rating-display">4.5 / 5.0</span>
                </div>
                <input id="rating-slider" class="write-slider" type="range" min="0.5" max="5.0" step="0.5" value="4.5" aria-label="별점 조절" />
                <div class="write-pills" id="rating-presets">
                  <button type="button" class="pill-btn" data-rating-preset="5.0">★ 5.0 인생맛집</button>
                  <button type="button" class="pill-btn is-active" data-rating-preset="4.5">★ 4.5 강추</button>
                  <button type="button" class="pill-btn" data-rating-preset="4.0">★ 4.0 맛있음</button>
                  <button type="button" class="pill-btn" data-rating-preset="3.5">★ 3.5 무난</button>
                  <button type="button" class="pill-btn" data-rating-preset="3.0">★ 3.0 보통</button>
                </div>
              </div>
            </div>

            <!-- Place Name -->
            <div class="write-field">
              <label class="write-label" id="place-label" for="field-place">가게 / 장소 이름 *</label>
              <input id="field-place" class="write-input" type="text" placeholder="예: 이치란 라멘 도톤보리점" required />
            </div>

            <!-- City -->
            <div class="write-field">
              <label class="write-label" for="field-city">도시 / 지역</label>
              <div class="write-pills" style="margin-bottom:8px;">
                <button type="button" class="pill-btn pill-btn--city is-active" data-city-chip="오사카">오사카</button>
                <button type="button" class="pill-btn pill-btn--city" data-city-chip="교토">교토</button>
                <button type="button" class="pill-btn pill-btn--city" data-city-chip="도쿄">도쿄</button>
                <button type="button" class="pill-btn pill-btn--city" data-city-chip="서울">서울</button>
                <button type="button" class="pill-btn pill-btn--city" data-city-chip="부산">부산</button>
                <button type="button" class="pill-btn pill-btn--city" data-city-chip="제주">제주</button>
              </div>
              <input id="field-city" class="write-input" type="text" value="오사카" placeholder="직접 입력 가능" />
            </div>

            <!-- GPS Location -->
            <div class="write-field">
              <label class="write-label">지도 핀 위치 <span class="write-label__opt">(음식점에서 1탭으로 자동 입력)</span></label>
              <div class="write-gps-bar">
                <button type="button" id="gps-btn" class="write-btn-secondary">📍 현재 위치 가져오기 (GPS)</button>
                <span id="gps-status" class="write-gps-status">위치 미지정 시 도시 기본 좌표 적용</span>
              </div>
              <div id="write-map-wrap" class="write-map-wrap is-hidden">
                <div id="write-map" aria-label="핀 위치 미리보기 지도"></div>
              </div>
              <input type="hidden" id="field-lat" />
              <input type="hidden" id="field-lng" />
            </div>

            <!-- One-line verdict -->
            <div class="write-field">
              <label class="write-label" for="field-verdict">한줄평 <span class="write-label__opt">(카드 &amp; 지도 팝업에 표시)</span></label>
              <input id="field-verdict" class="write-input" type="text" placeholder="예: 진한 돈코츠 국물에 비밀소스 3배 조합 최고!" />
            </div>

            <!-- Review Body -->
            <div class="write-field">
              <label class="write-label" for="field-body">상세 후기 <span class="write-label__opt">(짧게 써도 OK · 자동 임시저장)</span></label>
              <textarea id="field-body" class="write-textarea" placeholder="맛, 분위기, 웨이팅 팁 등을 편하게 적어주세요."></textarea>
            </div>

            <!-- Collapsible Extra Metadata -->
            <details class="write-details">
              <summary>추가 정보 입력 (제목 · 추천 메뉴 · 가격대 · 주소 · 날짜 · 태그)</summary>
              <div class="write-details__grid">
                <div>
                  <label class="write-label" for="field-title">글 제목 <span class="write-label__opt">(비우면 자동 생성)</span></label>
                  <input id="field-title" class="write-input" type="text" placeholder="예: 도톤보리 새벽 혼밥 성지 이치란" />
                </div>
                <div>
                  <label class="write-label" for="field-date">방문 날짜</label>
                  <input id="field-date" class="write-input" type="date" />
                </div>
                <div>
                  <label class="write-label" id="menu-label" for="field-menu">추천 메뉴</label>
                  <input id="field-menu" class="write-input" type="text" placeholder="예: 돈코츠 라멘, 반숙 계란" />
                </div>
                <div>
                  <label class="write-label" id="price-label" for="field-price">가격대</label>
                  <input id="field-price" class="write-input" type="text" placeholder="예: 1,200엔" />
                </div>
                <div>
                  <label class="write-label" for="field-address">주소</label>
                  <input id="field-address" class="write-input" type="text" placeholder="GPS 사용 시 자동 입력" />
                </div>
                <div>
                  <label class="write-label" for="field-tags">태그 <span class="write-label__opt">(쉼표 구분)</span></label>
                  <input id="field-tags" class="write-input" type="text" placeholder="예: 오사카, 도톤보리, 라멘" />
                </div>
              </div>
            </details>

            <div class="write-alert write-alert--error is-hidden" id="publish-error"></div>
            <button type="submit" id="publish-btn" class="write-btn-primary">블로그에 바로 올리기</button>
          </form>
        </div>
      </div>
    </section>
    """
    extra_head = (
        '<meta name="robots" content="noindex, nofollow" />\n'
        '  <meta name="theme-color" content="#ffffff" />\n'
        '  <link rel="manifest" href="/assets/manifest.json" />\n'
        f'  <link rel="stylesheet" href="{LEAFLET_CSS}" />'
    )
    extra_scripts = (
        f'  <script src="{LEAFLET_JS}"></script>\n'
        '  <script src="/assets/js/write.js"></script>'
    )
    return render_layout(
        config,
        page_title="모바일 글쓰기",
        description="미식여정 모바일 빠른 글쓰기",
        active_nav="",
        body_html=body,
        extra_head=extra_head,
        extra_scripts=extra_scripts,
    )


def build_404_page(config: dict[str, Any]) -> str:
    body = """
    <section class="not-found">
      <div class="container container--reading">
        <p class="not-found__code">404</p>
        <h1 class="not-found__title">페이지를 찾을 수 없습니다</h1>
        <p class="not-found__desc">주소가 변경되었거나 삭제된 글일 수 있습니다.</p>
        <a class="btn-outline" href="/">홈으로 돌아가기 &rarr;</a>
      </div>
    </section>
    """
    return render_layout(
        config,
        page_title="페이지를 찾을 수 없습니다",
        description="요청하신 페이지를 찾을 수 없습니다.",
        active_nav="",
        body_html=body,
    )


# ---------------------------------------------------------------------------
# Main Build Pipeline
# ---------------------------------------------------------------------------
def load_posts() -> list[dict[str, Any]]:
    posts: list[dict[str, Any]] = []
    if not CONTENT_DIR.exists():
        return posts

    for md_file in sorted(CONTENT_DIR.glob("*.md")):
        raw = md_file.read_text(encoding="utf-8")
        meta, body_md = parse_frontmatter(raw)

        slug = str(meta.get("slug") or re.sub(r"^\d{4}-\d{2}-\d{2}-", "", md_file.stem))
        date_str = str(meta.get("date") or md_file.stem[:10] or datetime.date.today().isoformat())
        title = str(meta.get("title") or slug)
        category = str(meta.get("category") or "여행기")
        summary = str(meta.get("summary") or "").strip()
        if not summary:
            plain = strip_markdown(body_md)
            summary = (plain[:115] + "…") if len(plain) > 115 else plain

        rating_val = meta.get("rating")
        rating: float | None = None
        if rating_val is not None and str(rating_val).strip() != "":
            try:
                rating = round(float(rating_val), 1)
            except (TypeError, ValueError):
                rating = None

        lat = meta.get("lat")
        lng = meta.get("lng")
        try:
            lat_f = float(lat) if lat is not None else None
            lng_f = float(lng) if lng is not None else None
        except (TypeError, ValueError):
            lat_f, lng_f = None, None

        tags = meta.get("tags") or []
        if isinstance(tags, str):
            tags = [t.strip() for t in tags.split(",") if t.strip()]

        posts.append(
            {
                "slug": slug,
                "url": f"/posts/{slug}/",
                "title": title,
                "date": date_str,
                "category": category,
                "city": str(meta.get("city") or ""),
                "place": str(meta.get("place") or ""),
                "address": str(meta.get("address") or ""),
                "rating": rating,
                "verdict": str(meta.get("verdict") or ""),
                "menu": str(meta.get("menu") or ""),
                "price": str(meta.get("price") or ""),
                "lat": lat_f,
                "lng": lng_f,
                "cover": str(meta.get("cover") or ""),
                "summary": summary,
                "tags": tags,
                "reading_minutes": estimate_reading_minutes(body_md),
                "html": render_markdown(body_md),
            }
        )

    posts.sort(key=lambda p: (p["date"], p["slug"]), reverse=True)
    return posts


def build_site() -> None:
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    posts = load_posts()

    if DIST_DIR.exists():
        shutil.rmtree(DIST_DIR)
    DIST_DIR.mkdir(parents=True, exist_ok=True)

    # Copy static assets & images
    if STATIC_DIR.exists():
        for item in STATIC_DIR.iterdir():
            dest = DIST_DIR / item.name
            if item.is_dir():
                shutil.copytree(item, dest)
            else:
                shutil.copy2(item, dest)

    # Home page
    (DIST_DIR / "index.html").write_text(build_home_page(config, posts), encoding="utf-8")

    # Detail post pages
    for idx, post in enumerate(posts):
        next_post = posts[idx - 1] if idx > 0 else None
        prev_post = posts[idx + 1] if idx + 1 < len(posts) else None
        post_dir = DIST_DIR / "posts" / post["slug"]
        post_dir.mkdir(parents=True, exist_ok=True)
        (post_dir / "index.html").write_text(
            build_post_page(config, post, prev_post, next_post),
            encoding="utf-8",
        )

    # Places dataset & Interactive Map Page
    places = [
        {
            "slug": p["slug"],
            "title": p["title"],
            "place": p["place"] or p["title"],
            "city": p["city"] or "기타",
            "category": p["category"],
            "rating": p["rating"],
            "verdict": p["verdict"],
            "summary": p["summary"],
            "address": p["address"],
            "cover": p["cover"],
            "date": p["date"],
            "lat": p["lat"],
            "lng": p["lng"],
            "url": p["url"],
        }
        for p in posts
        if p["lat"] is not None and p["lng"] is not None
    ]

    map_dir = DIST_DIR / "map"
    map_dir.mkdir(parents=True, exist_ok=True)
    (map_dir / "index.html").write_text(build_map_page(config, places), encoding="utf-8")

    # Mobile quick-writer page (/write/, excluded from sitemap)
    write_dir = DIST_DIR / "write"
    write_dir.mkdir(parents=True, exist_ok=True)
    (write_dir / "index.html").write_text(build_write_page(config), encoding="utf-8")

    # 404 page
    (DIST_DIR / "404.html").write_text(build_404_page(config), encoding="utf-8")

    # JSON feeds (for integrations or future search)
    public_posts = [{k: v for k, v in p.items() if k != "html"} for p in posts]
    (DIST_DIR / "posts.json").write_text(
        json.dumps(public_posts, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (DIST_DIR / "places.json").write_text(
        json.dumps(places, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # Sitemap & robots.txt
    base_url = config["base_url"].rstrip("/")
    urls = [f"{base_url}/", f"{base_url}/map/"] + [f"{base_url}{p['url']}" for p in posts]
    sitemap_entries = "\n".join(f"  <url><loc>{html.escape(u)}</loc></url>" for u in urls)
    (DIST_DIR / "sitemap.xml").write_text(
        f'<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{sitemap_entries}\n"
        f"</urlset>\n",
        encoding="utf-8",
    )
    (DIST_DIR / "robots.txt").write_text(
        f"User-agent: *\nAllow: /\nSitemap: {base_url}/sitemap.xml\n",
        encoding="utf-8",
    )

    print(f"[build] Done: {len(posts)} posts, {len(places)} map pins -> {DIST_DIR}")


def serve_site(port: int) -> None:
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(DIST_DIR))
    socketserver.TCPServer.allow_reuse_address = True
    with socketserver.TCPServer(("127.0.0.1", port), handler) as httpd:
        print(f"[serve] Previewing blog at http://127.0.0.1:{port}  (Ctrl+C to stop)")
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\n[serve] Stopped.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Build Foodie Travel static blog")
    parser.add_argument("--serve", action="store_true", help="Serve dist/ locally after build")
    parser.add_argument("--port", type=int, default=8000, help="Local preview port (default: 8000)")
    args = parser.parse_args()

    build_site()
    if args.serve:
        serve_site(args.port)


if __name__ == "__main__":
    main()
