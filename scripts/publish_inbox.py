#!/usr/bin/env python3
"""
Inbox Auto-Publisher for 미식여정 (Foodie Travel)
=================================================
Supports BOTH:
  1. Date/topic subfolders inside `inbox/` (recommended for travel!):
       inbox/2026-12-30-이치란라멘/{memo.txt, *.jpg}
       inbox/2026-12-31-가이유칸/{memo.txt, *.jpg}
     -> Processes ALL subfolders in chronological order in a single run!
     -> Automatically infers post date from folder prefix (YYYY-MM-DD or YYYYMMDD).
  2. Flat files directly inside `inbox/` (memo.txt + *.jpg) for quick single posts.

Pipeline per job:
  1. Reads `memo.txt` (UTF-8 / CP949) and original photos (.jpg/.jpeg/.png/.webp/.bmp/.tiff).
  2. Auto-orients photos via EXIF, resizes to max width 1200px, and compresses to WebP (quality=80%).
  3. Moves optimized WebP photos to `static/images/posts/<slug>/`.
  4. Generates a structured Markdown post in `content/posts/<YYYY-MM-DD>-<slug>.md`.
  5. Safely archives processed raw files/folders into `inbox/_archive/` (gitignored).
  6. Automatically rebuilds the static site via `scripts/build.py`.
"""

from __future__ import annotations

import argparse
import datetime
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps

try:
    import pillow_heif  # type: ignore

    pillow_heif.register_heif_opener()
    HEIF_SUPPORTED = True
except ImportError:
    HEIF_SUPPORTED = False

ROOT_DIR = Path(__file__).resolve().parent.parent
INBOX_DIR = ROOT_DIR / "inbox"
ARCHIVE_DIR = INBOX_DIR / "_archive"
POSTS_DIR = ROOT_DIR / "content" / "posts"
IMAGES_POSTS_DIR = ROOT_DIR / "static" / "images" / "posts"
BUILD_SCRIPT = ROOT_DIR / "scripts" / "build.py"

MAX_WIDTH = 1200
WEBP_QUALITY = 80
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}
if HEIF_SUPPORTED:
    IMAGE_EXTS.update({".heic", ".heif"})

KEY_ALIASES: dict[str, str] = {
    "제목": "title",
    "title": "title",
    "날짜": "date",
    "방문일": "date",
    "date": "date",
    "카테고리": "category",
    "분류": "category",
    "category": "category",
    "도시": "city",
    "지역": "city",
    "city": "city",
    "장소": "place",
    "식당": "place",
    "가게": "place",
    "상호": "place",
    "place": "place",
    "주소": "address",
    "address": "address",
    "별점": "rating",
    "평점": "rating",
    "맛평가": "rating",
    "rating": "rating",
    "한줄평": "verdict",
    "총평": "verdict",
    "verdict": "verdict",
    "추천메뉴": "menu",
    "메뉴": "menu",
    "menu": "menu",
    "가격대": "price",
    "가격": "price",
    "price": "price",
    "위도": "lat",
    "lat": "lat",
    "경도": "lng",
    "lng": "lng",
    "lon": "lng",
    "태그": "tags",
    "tags": "tags",
    "슬러그": "slug",
    "slug": "slug",
    "요약": "summary",
    "summary": "summary",
}

DEFAULT_CITY_COORDS: dict[str, tuple[float, float]] = {
    "오사카": (34.6687, 135.5013),
    "교토": (35.0116, 135.7681),
    "도쿄": (35.6762, 139.6503),
    "후쿠오카": (33.5902, 130.4017),
    "삿포로": (43.0618, 141.3545),
    "나고야": (35.1815, 136.9066),
    "서울": (37.5665, 126.9780),
    "부산": (35.1796, 129.0756),
    "제주": (33.4996, 126.5312),
    "강릉": (37.7519, 128.8761),
    "경주": (35.8562, 129.2247),
    "전주": (35.8242, 127.1480),
}


def read_memo_text(memo_path: Path) -> str:
    for enc in ("utf-8-sig", "utf-8", "cp949", "euc-kr"):
        try:
            return memo_path.read_text(encoding=enc)
        except UnicodeDecodeError:
            continue
    return memo_path.read_text(encoding="utf-8", errors="replace")


def parse_folder_hints(folder_name: str) -> tuple[str | None, str | None]:
    """Extract optional YYYY-MM-DD date and label from subfolder names like '2026-12-31-가이유칸'."""
    m = re.match(r"^(\d{4})[-_.]?(\d{2})[-_.]?(\d{2})(?:[-_\s]+(.*))?$", folder_name.strip())
    if m:
        y, mo, d, rest = m.group(1), m.group(2), m.group(3), (m.group(4) or "").strip()
        try:
            iso = datetime.date(int(y), int(mo), int(d)).isoformat()
            return iso, (rest if rest else None)
        except ValueError:
            pass
    return None, folder_name.strip() or None


def slugify(text: str, date_str: str) -> str:
    cleaned = text.strip().lower()
    ascii_part = re.sub(r"[^a-z0-9]+", "-", cleaned).strip("-")
    if ascii_part and len(ascii_part) >= 3:
        return ascii_part[:60]
    stamp = datetime.datetime.now().strftime("%H%M%S")
    return f"post-{date_str.replace('-', '')}-{stamp}"


def extract_rating_from_text(text: str) -> float | None:
    num_match = re.search(r"([0-5](?:\.\d)?)\s*(?:/\s*5|점)?", text)
    if num_match:
        val = float(num_match.group(1))
        if 0.0 <= val <= 5.0:
            return round(val, 1)
    full_stars = text.count("★")
    if full_stars > 0:
        return float(min(5, full_stars))
    return None


def parse_memo(
    raw_text: str,
    *,
    default_date: str | None = None,
    default_title: str | None = None,
) -> tuple[dict[str, Any], str]:
    lines = raw_text.splitlines()
    meta: dict[str, Any] = {}
    body_start_idx = 0

    for idx, line in enumerate(lines):
        stripped = line.strip()
        if stripped == "---":
            body_start_idx = idx + 1
            break
        if not stripped:
            if meta:
                body_start_idx = idx + 1
                break
            continue

        kv_match = re.match(r"^([가-힣A-Za-z0-9_\s]{1,14})\s*[:：]\s*(.+)$", stripped)
        if kv_match:
            raw_key = kv_match.group(1).strip().lower()
            mapped_key = KEY_ALIASES.get(raw_key)
            if mapped_key:
                meta[mapped_key] = kv_match.group(2).strip()
                body_start_idx = idx + 1
                continue

        body_start_idx = idx
        break

    body = "\n".join(lines[body_start_idx:]).strip()

    if "title" not in meta:
        body_lines = [ln.strip() for ln in body.splitlines() if ln.strip()]
        if body_lines:
            meta["title"] = body_lines[0].lstrip("#").strip()
            body = "\n".join(body.splitlines()[1:]).strip()
        elif default_title:
            meta["title"] = default_title
        else:
            meta["title"] = "새로운 맛집·여행 기록"

    meta.setdefault("date", default_date or datetime.date.today().isoformat())

    if "rating" in meta:
        meta["rating"] = extract_rating_from_text(str(meta["rating"]))
    else:
        m_rate = re.search(r"(?:별점|평점|맛평가)\s*[:：]?\s*([0-5](?:\.\d)?|★+☆*)", body)
        if m_rate:
            meta["rating"] = extract_rating_from_text(m_rate.group(1))

    if "category" not in meta:
        combined = f"{meta.get('title', '')} {body}"
        if any(k in combined for k in ("카페", "커피", "디저트", "베이커리", "라떼")):
            meta["category"] = "카페"
        elif meta.get("rating") is not None and any(
            k in combined
            for k in ("오사카성", "가이유칸", "해유관", "수족관", "대관람차", "USJ", "유니버셜", "전망대", "신사", "청수사", "금각사", "레고", "돈키호테", "쇼핑몰", "파크스")
        ):
            meta["category"] = "명소"
        elif meta.get("rating") is not None or any(
            k in combined
            for k in ("맛집", "라멘", "스시", "초밥", "식당", "우동", "타코야키", "야키니쿠", "로바타야키", "고기", "국밥")
        ):
            meta["category"] = "맛집"
        elif any(
            k in combined
            for k in ("오사카성", "가이유칸", "해유관", "수족관", "대관람차", "USJ", "유니버셜", "전망대", "신사", "청수사", "금각사", "레고", "돈키호테", "쇼핑몰", "파크스")
        ):
            meta["category"] = "명소"
        else:
            meta["category"] = "여행기"

    if "city" not in meta:
        combined = f"{meta.get('title', '')} {meta.get('address', '')} {body}"
        for city_name in DEFAULT_CITY_COORDS:
            if city_name in combined:
                meta["city"] = city_name
                break
        meta.setdefault("city", "여행")

    if ("lat" not in meta or "lng" not in meta) and meta.get("city") in DEFAULT_CITY_COORDS:
        lat, lng = DEFAULT_CITY_COORDS[meta["city"]]
        meta["lat"] = lat
        meta["lng"] = lng
        meta["_coords_inferred"] = True

    raw_tags = meta.get("tags", "")
    if isinstance(raw_tags, str):
        tags = [t.strip().lstrip("#") for t in re.split(r"[,，]+", raw_tags) if t.strip()]
    else:
        tags = list(raw_tags)
    if not tags:
        tags = [t for t in [meta.get("city"), meta.get("category")] if t]
    meta["tags"] = tags

    if meta.get("slug"):
        meta["slug"] = slugify(str(meta["slug"]), meta["date"])
    else:
        meta["slug"] = slugify(str(meta["title"]), meta["date"])

    return meta, body


def find_images_in_dir(target_dir: Path) -> list[Path]:
    images: list[Path] = []
    if not target_dir.exists():
        return images
    for path in sorted(target_dir.iterdir(), key=lambda p: p.name.lower()):
        if not path.is_file():
            continue
        if path.suffix.lower() in IMAGE_EXTS:
            images.append(path)
        elif path.suffix.lower() in {".heic", ".heif"} and not HEIF_SUPPORTED:
            print(f"[warn] Skipping {path.name} (HEIC support requires `pip install pillow-heif`).")
    return images


def discover_jobs() -> list[dict[str, Any]]:
    """Find date/topic subfolders inside inbox/ plus optional flat files at inbox/ root."""
    jobs: list[dict[str, Any]] = []
    if not INBOX_DIR.exists():
        return jobs

    # 1. Subfolders (e.g., inbox/2026-12-30-이치란라멘/, inbox/2026-12-31-가이유칸/)
    for entry in sorted(INBOX_DIR.iterdir(), key=lambda p: p.name.lower()):
        if not entry.is_dir():
            continue
        if entry.name.startswith(("_", ".")):
            continue
        memo_path = entry / "memo.txt"
        images = find_images_in_dir(entry)
        if memo_path.exists() or images:
            jobs.append(
                {
                    "kind": "folder",
                    "dir": entry,
                    "label": entry.name,
                    "memo": memo_path if memo_path.exists() else None,
                    "images": images,
                }
            )

    # 2. Flat files directly inside inbox/
    root_memo = INBOX_DIR / "memo.txt"
    root_images = find_images_in_dir(INBOX_DIR)
    if root_memo.exists() or root_images:
        jobs.append(
            {
                "kind": "root",
                "dir": INBOX_DIR,
                "label": "inbox",
                "memo": root_memo if root_memo.exists() else None,
                "images": root_images,
            }
        )

    return jobs


def optimize_to_webp(
    src: Path, dest: Path, max_width: int = MAX_WIDTH, quality: int = WEBP_QUALITY
) -> dict[str, Any]:
    orig_bytes = src.stat().st_size
    with Image.open(src) as img:
        img = ImageOps.exif_transpose(img)
        orig_w, orig_h = img.size

        if orig_w > max_width:
            ratio = max_width / float(orig_w)
            new_size = (max_width, max(1, round(orig_h * ratio)))
            img = img.resize(new_size, Image.Resampling.LANCZOS)
        new_w, new_h = img.size

        if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
            img = img.convert("RGBA")
        else:
            img = img.convert("RGB")

        dest.parent.mkdir(parents=True, exist_ok=True)
        img.save(dest, format="WEBP", quality=quality, method=6)

    new_bytes = dest.stat().st_size
    saved_pct = (1.0 - (new_bytes / orig_bytes)) * 100 if orig_bytes > 0 else 0.0
    return {
        "src": src.name,
        "dest": dest.name,
        "orig_size": f"{orig_w}x{orig_h}",
        "new_size": f"{new_w}x{new_h}",
        "orig_kb": orig_bytes / 1024,
        "new_kb": new_bytes / 1024,
        "saved_pct": saved_pct,
    }


def yaml_quote(val: str) -> str:
    escaped = val.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def generate_markdown(meta: dict[str, Any], body: str, image_urls: list[str]) -> str:
    fm_lines = ["---"]
    fm_lines.append(f"title: {yaml_quote(str(meta['title']))}")
    fm_lines.append(f"date: {yaml_quote(str(meta['date']))}")
    fm_lines.append(f"slug: {yaml_quote(str(meta['slug']))}")
    fm_lines.append(f"category: {yaml_quote(str(meta['category']))}")
    fm_lines.append(f"city: {yaml_quote(str(meta.get('city', '')))}")

    if meta.get("place"):
        fm_lines.append(f"place: {yaml_quote(str(meta['place']))}")
    if meta.get("address"):
        fm_lines.append(f"address: {yaml_quote(str(meta['address']))}")
    if meta.get("rating") is not None:
        fm_lines.append(f"rating: {meta['rating']}")
    if meta.get("verdict"):
        fm_lines.append(f"verdict: {yaml_quote(str(meta['verdict']))}")
    if meta.get("menu"):
        fm_lines.append(f"menu: {yaml_quote(str(meta['menu']))}")
    if meta.get("price"):
        fm_lines.append(f"price: {yaml_quote(str(meta['price']))}")
    if meta.get("lat") is not None and meta.get("lng") is not None:
        fm_lines.append(f"lat: {meta['lat']}")
        fm_lines.append(f"lng: {meta['lng']}")
    if image_urls:
        fm_lines.append(f"cover: {yaml_quote(image_urls[0])}")
    if meta.get("summary"):
        fm_lines.append(f"summary: {yaml_quote(str(meta['summary']))}")
    if meta.get("tags"):
        tags_str = ", ".join(yaml_quote(str(t)) for t in meta["tags"])
        fm_lines.append(f"tags: [{tags_str}]")
    fm_lines.append("---")

    sections: list[str] = ["\n".join(fm_lines), ""]
    if body:
        sections.append(body)
    else:
        sections.append(f"{meta.get('place') or meta['title']} 방문 기록입니다.")

    extra_images = image_urls[1:] if len(image_urls) > 1 else []
    if extra_images:
        sections.append("")
        sections.append("## 사진 기록")
        sections.append("")
        place_label = meta.get("place") or meta["title"]
        for idx, url in enumerate(extra_images, start=2):
            sections.append(f"![{place_label} 사진 {idx}]({url})")
            sections.append("")

    return "\n".join(sections).rstrip() + "\n"


def unique_slug(base_slug: str, date_str: str) -> str:
    candidate = base_slug
    counter = 2
    while (POSTS_DIR / f"{date_str}-{candidate}.md").exists():
        candidate = f"{base_slug}-{counter}"
        counter += 1
    return candidate


def process_job(job: dict[str, Any], args: argparse.Namespace) -> None:
    memo_path: Path | None = job["memo"]
    images: list[Path] = job["images"]

    hint_date, hint_title = (
        parse_folder_hints(job["label"]) if job["kind"] == "folder" else (None, None)
    )

    if memo_path and memo_path.exists():
        raw_memo = read_memo_text(memo_path)
        meta, body = parse_memo(raw_memo, default_date=hint_date, default_title=hint_title)
    else:
        post_date = hint_date or datetime.date.today().isoformat()
        title = hint_title or f"{post_date} 여행 기록"
        meta = {
            "title": title,
            "date": post_date,
            "category": "여행기",
            "city": "여행",
            "slug": slugify(title, post_date),
            "tags": ["여행기"],
        }
        body = ""

    if args.slug and job["kind"] == "root":
        meta["slug"] = slugify(args.slug, meta["date"])
    meta["slug"] = unique_slug(meta["slug"], meta["date"])

    slug = meta["slug"]
    date_str = meta["date"]
    post_file = POSTS_DIR / f"{date_str}-{slug}.md"
    img_out_dir = IMAGES_POSTS_DIR / slug

    print(f"\n[inbox:{job['label']}] 제목: {meta['title']}")
    print(f"  날짜: {date_str} | 슬러그: {slug} | 카테고리: {meta['category']} | 도시: {meta.get('city', '-')}")
    if meta.get("rating") is not None:
        print(f"  별점: ★ {meta['rating']:.1f} / 5.0")
    if meta.get("_coords_inferred"):
        print(f"  안내: 위도/경도가 없어 '{meta['city']}' 대표 좌표({meta['lat']}, {meta['lng']})를 적용했습니다.")
    print(f"  발견된 원본 사진: {len(images)}장")

    if args.dry_run:
        print(f"  [dry-run] 마크다운 생성 예정: {post_file.relative_to(ROOT_DIR)}")
        print(f"  [dry-run] WebP 저장 예정 폴더: {img_out_dir.relative_to(ROOT_DIR)}")
        return

    image_urls: list[str] = []
    for idx, src in enumerate(images, start=1):
        out_name = f"{idx:02d}.webp"
        dest = img_out_dir / out_name
        stats = optimize_to_webp(src, dest, max_width=MAX_WIDTH, quality=WEBP_QUALITY)
        image_urls.append(f"/images/posts/{slug}/{out_name}")
        print(
            f"  - {stats['src']} ({stats['orig_size']}, {stats['orig_kb']:.1f}KB) "
            f"-> {stats['dest']} ({stats['new_size']}, {stats['new_kb']:.1f}KB, "
            f"{stats['saved_pct']:.1f}% 절감)"
        )

    POSTS_DIR.mkdir(parents=True, exist_ok=True)
    md_content = generate_markdown(meta, body, image_urls)
    post_file.write_text(md_content, encoding="utf-8")
    print(f"  마크다운 생성 완료: {post_file.relative_to(ROOT_DIR)}")

    if not args.keep_inbox:
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
        if job["kind"] == "folder":
            dest_archive = ARCHIVE_DIR / f"{stamp}-{job['label']}"
            shutil.move(str(job["dir"]), str(dest_archive))
            print(f"  원본 폴더 보관 완료: {dest_archive.relative_to(ROOT_DIR)}")
        else:
            batch_archive = ARCHIVE_DIR / f"{stamp}-{slug}"
            batch_archive.mkdir(parents=True, exist_ok=True)
            if memo_path and memo_path.exists():
                shutil.move(str(memo_path), str(batch_archive / memo_path.name))
            for src in images:
                shutil.move(str(src), str(batch_archive / src.name))
            print(f"  원본 파일 보관 완료: {batch_archive.relative_to(ROOT_DIR)}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Convert inbox photos (date subfolders or root) to 1200px WebP (80%) and generate Markdown posts."
    )
    parser.add_argument("--slug", help="Override generated slug (for single root post)")
    parser.add_argument("--keep-inbox", action="store_true", help="Keep original files in inbox/")
    parser.add_argument("--no-build", action="store_true", help="Skip rebuilding dist/ after publishing")
    parser.add_argument("--dry-run", action="store_true", help="Preview actions without modifying files")
    args = parser.parse_args()

    jobs = discover_jobs()
    if not jobs:
        print("[inbox] 처리할 폴더나 파일이 없습니다.")
        print("        예) inbox/2026-12-31-가이유칸/ 폴더를 만들고 사진 + memo.txt를 넣어주세요.")
        sys.exit(0)

    print(f"[inbox] 총 {len(jobs)}건의 포스팅 작업을 발견했습니다.")
    for job in jobs:
        process_job(job, args)

    if not args.dry_run and not args.no_build:
        print("\n[inbox] 정적 사이트 자동 빌드 실행 중...")
        subprocess.run([sys.executable, str(BUILD_SCRIPT)], check=True)


if __name__ == "__main__":
    main()
