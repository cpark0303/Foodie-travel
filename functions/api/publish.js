/**
 * Cloudflare Pages Function: POST /api/publish
 * Accepts PIN-authenticated mobile post payload (metadata + body + client-compressed WebP base64 images)
 * and creates ONE atomic GitHub commit via the Git Data API so Cloudflare Pages rebuilds once.
 */

const DEFAULT_REPO = "cpark0303/Foodie-travel";
const DEFAULT_BRANCH = "main";
const MAX_IMAGES = 10;
const MAX_IMAGE_BASE64_LEN = 2_500_000; // ~1.8 MB per compressed WebP (safety cap)

async function sha256Bytes(text) {
  const data = new TextEncoder().encode(String(text || ""));
  const hashBuf = await crypto.subtle.digest("SHA-256", data);
  return new Uint8Array(hashBuf);
}

async function timingSafeEqual(a, b) {
  const ha = await sha256Bytes(a);
  const hb = await sha256Bytes(b);
  let diff = 0;
  for (let i = 0; i < ha.length; i++) {
    diff |= ha[i] ^ hb[i];
  }
  return diff === 0;
}

function jsonResponse(body, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "no-store",
    },
  });
}

function yamlQuote(val) {
  const s = String(val ?? "").replace(/\\/g, "\\\\").replace(/"/g, '\\"').replace(/\r?\n/g, " ");
  return `"${s}"`;
}

function sanitizeSlug(raw, dateStr) {
  const ascii = String(raw || "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 56);
  if (ascii && ascii.length >= 3) return ascii;
  const now = new Date();
  const stamp =
    String(now.getUTCHours()).padStart(2, "0") +
    String(now.getUTCMinutes()).padStart(2, "0") +
    String(now.getUTCSeconds()).padStart(2, "0");
  return `spot-${dateStr.replace(/-/g, "")}-${stamp}`;
}

function formatTodayKst() {
  const now = new Date(Date.now() + 9 * 60 * 60 * 1000);
  const y = now.getUTCFullYear();
  const m = String(now.getUTCMonth() + 1).padStart(2, "0");
  const d = String(now.getUTCDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

function buildMarkdown(meta, bodyText, imageUrls) {
  const fm = ["---"];
  fm.push(`title: ${yamlQuote(meta.title)}`);
  fm.push(`date: ${yamlQuote(meta.date)}`);
  fm.push(`slug: ${yamlQuote(meta.slug)}`);
  fm.push(`category: ${yamlQuote(meta.category)}`);
  fm.push(`city: ${yamlQuote(meta.city)}`);
  if (meta.place) fm.push(`place: ${yamlQuote(meta.place)}`);
  if (meta.address) fm.push(`address: ${yamlQuote(meta.address)}`);
  if (meta.rating !== null && meta.rating !== undefined) fm.push(`rating: ${meta.rating}`);
  if (meta.verdict) fm.push(`verdict: ${yamlQuote(meta.verdict)}`);
  if (meta.menu) fm.push(`menu: ${yamlQuote(meta.menu)}`);
  if (meta.price) fm.push(`price: ${yamlQuote(meta.price)}`);
  if (meta.lat !== null && meta.lng !== null) {
    fm.push(`lat: ${meta.lat}`);
    fm.push(`lng: ${meta.lng}`);
  }
  if (imageUrls.length > 0) fm.push(`cover: ${yamlQuote(imageUrls[0])}`);
  if (meta.summary) fm.push(`summary: ${yamlQuote(meta.summary)}`);
  if (meta.tags.length > 0) {
    fm.push(`tags: [${meta.tags.map((t) => yamlQuote(t)).join(", ")}]`);
  }
  fm.push("---");

  const sections = [fm.join("\n"), ""];
  const trimmedBody = String(bodyText || "").trim();
  if (trimmedBody) {
    sections.push(trimmedBody);
  } else if (meta.verdict) {
    sections.push(meta.verdict);
  } else {
    sections.push(`${meta.place || meta.title} 방문 기록입니다.`);
  }

  // First image is hero cover; embed additional photos neatly below
  const extraImages = imageUrls.slice(1);
  if (extraImages.length > 0) {
    sections.push("");
    sections.push("## 현장 사진");
    sections.push("");
    const label = meta.place || meta.title;
    extraImages.forEach((url, idx) => {
      sections.push(`![${label} 사진 ${idx + 2}](${url})`);
      sections.push("");
    });
  }

  return sections.join("\n").trimEnd() + "\n";
}

async function ghApi(token, path, options = {}) {
  const res = await fetch(`https://api.github.com${path}`, {
    method: options.method || "GET",
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/vnd.github+json",
      "X-GitHub-Api-Version": "2022-11-28",
      "User-Agent": "Foodie-Travel-Mobile-Writer/1.0",
      ...(options.body ? { "Content-Type": "application/json" } : {}),
    },
    body: options.body ? JSON.stringify(options.body) : undefined,
  });

  const text = await res.text();
  let json = null;
  try {
    json = text ? JSON.parse(text) : null;
  } catch {
    json = { message: text };
  }

  if (!res.ok) {
    const msg = json?.message || `GitHub API HTTP ${res.status}`;
    throw new Error(`GitHub API 오류 (${res.status}): ${msg}`);
  }
  return json;
}

export async function onRequestPost(context) {
  const { request, env } = context;

  if (!env.WRITE_PIN || !env.GITHUB_TOKEN) {
    return jsonResponse(
      {
        ok: false,
        error:
          "Cloudflare Pages 환경변수(WRITE_PIN, GITHUB_TOKEN)가 설정되지 않았습니다. 대시보드에서 환경변수를 먼저 등록해 주세요.",
      },
      503
    );
  }

  let payload;
  try {
    payload = await request.json();
  } catch {
    return jsonResponse({ ok: false, error: "요청 JSON을 읽을 수 없습니다." }, 400);
  }

  // 1. Verify PIN
  const pin = String(payload?.pin || "").trim();
  if (!pin || !(await timingSafeEqual(pin, String(env.WRITE_PIN).trim()))) {
    return jsonResponse({ ok: false, error: "비밀번호(PIN)가 올바르지 않습니다." }, 401);
  }

  // 2. Validate & normalize fields
  const place = String(payload.place || "").trim();
  const city = String(payload.city || "오사카").trim();
  const category = ["맛집", "카페", "명소", "여행기"].includes(payload.category)
    ? payload.category
    : "맛집";
  const rawTitle = String(payload.title || "").trim();
  const title = rawTitle || (place ? `${city} ${place} 방문 기록` : "");
  if (!title) {
    return jsonResponse({ ok: false, error: "가게/장소 이름 또는 제목을 입력해 주세요." }, 400);
  }

  const rawDate = String(payload.date || "").trim();
  const dateStr = /^\d{4}-\d{2}-\d{2}$/.test(rawDate) ? rawDate : formatTodayKst();

  let rating = null;
  if (
    payload.rating !== null &&
    payload.rating !== undefined &&
    String(payload.rating).trim() !== ""
  ) {
    const parsed = Number(payload.rating);
    if (!Number.isNaN(parsed) && parsed >= 0.5 && parsed <= 5.0) {
      rating = Math.round(parsed * 10) / 10;
    }
  }

  let lat = null;
  let lng = null;
  if (
    payload.lat !== null &&
    payload.lat !== undefined &&
    payload.lng !== null &&
    payload.lng !== undefined &&
    String(payload.lat).trim() !== "" &&
    String(payload.lng).trim() !== ""
  ) {
    const pLat = Number(payload.lat);
    const pLng = Number(payload.lng);
    if (
      !Number.isNaN(pLat) &&
      !Number.isNaN(pLng) &&
      pLat >= -90 &&
      pLat <= 90 &&
      pLng >= -180 &&
      pLng <= 180
    ) {
      lat = Math.round(pLat * 1_000_000) / 1_000_000;
      lng = Math.round(pLng * 1_000_000) / 1_000_000;
    }
  }

  const verdict = String(payload.verdict || "").trim();
  const bodyText = String(payload.body || "").trim();
  const summary =
    String(payload.summary || "").trim() ||
    verdict ||
    (bodyText ? bodyText.replace(/\s+/g, " ").slice(0, 110) : `${city} ${place || title} 방문 기록`);

  const rawTags = String(payload.tags || "").trim();
  const tags = rawTags
    ? rawTags
        .split(/[,，#]+/)
        .map((t) => t.trim())
        .filter(Boolean)
    : [city, category].filter(Boolean);

  // 3. Validate images
  const images = Array.isArray(payload.images) ? payload.images : [];
  if (images.length > MAX_IMAGES) {
    return jsonResponse(
      { ok: false, error: `사진은 한 번에 최대 ${MAX_IMAGES}장까지 올릴 수 있습니다.` },
      400
    );
  }

  const cleanImages = [];
  for (let i = 0; i < images.length; i++) {
    const b64 = String(images[i]?.base64 || "").replace(/^data:image\/[a-z+]+;base64,/i, "").trim();
    if (!b64) continue;
    if (b64.length > MAX_IMAGE_BASE64_LEN) {
      return jsonResponse(
        { ok: false, error: `${i + 1}번째 사진 용량이 너무 큽니다. 다시 선택해 주세요.` },
        413
      );
    }
    cleanImages.push(b64);
  }

  const repo = String(env.GITHUB_REPO || DEFAULT_REPO).trim();
  const branch = String(env.GITHUB_BRANCH || DEFAULT_BRANCH).trim();
  const token = String(env.GITHUB_TOKEN).trim();

  // Unique slug (timestamp suffix guarantees zero collision with existing posts)
  const slug = sanitizeSlug(payload.slug || "", dateStr);

  const meta = {
    title,
    date: dateStr,
    slug,
    category,
    city,
    place: place || title,
    address: String(payload.address || "").trim(),
    rating,
    verdict,
    menu: String(payload.menu || "").trim(),
    price: String(payload.price || "").trim(),
    lat,
    lng,
    summary,
    tags,
  };

  const imageUrls = cleanImages.map(
    (_, idx) => `/images/posts/${slug}/${String(idx + 1).padStart(2, "0")}.webp`
  );
  const mdContent = buildMarkdown(meta, bodyText, imageUrls);
  const mdPath = `content/posts/${dateStr}-${slug}.md`;

  try {
    // Atomic Git Data API commit (1 commit -> 1 Cloudflare Pages build)
    const refData = await ghApi(token, `/repos/${repo}/git/ref/heads/${branch}`);
    const headSha = refData.object.sha;

    const commitData = await ghApi(token, `/repos/${repo}/git/commits/${headSha}`);
    const baseTreeSha = commitData.tree.sha;

    // Create blobs in parallel
    const blobRequests = [
      ghApi(token, `/repos/${repo}/git/blobs`, {
        method: "POST",
        body: { content: mdContent, encoding: "utf-8" },
      }).then((blob) => ({ path: mdPath, sha: blob.sha })),
      ...cleanImages.map((b64, idx) =>
        ghApi(token, `/repos/${repo}/git/blobs`, {
          method: "POST",
          body: { content: b64, encoding: "base64" },
        }).then((blob) => ({
          path: `static/images/posts/${slug}/${String(idx + 1).padStart(2, "0")}.webp`,
          sha: blob.sha,
        }))
      ),
    ];

    const blobs = await Promise.all(blobRequests);

    const newTree = await ghApi(token, `/repos/${repo}/git/trees`, {
      method: "POST",
      body: {
        base_tree: baseTreeSha,
        tree: blobs.map((b) => ({
          path: b.path,
          mode: "100644",
          type: "blob",
          sha: b.sha,
        })),
      },
    });

    const commitMessage = `Mobile post: ${meta.place} (${dateStr})${
      rating !== null ? ` ★${rating}` : ""
    }`;

    const newCommit = await ghApi(token, `/repos/${repo}/git/commits`, {
      method: "POST",
      body: {
        message: commitMessage,
        tree: newTree.sha,
        parents: [headSha],
      },
    });

    await ghApi(token, `/repos/${repo}/git/refs/heads/${branch}`, {
      method: "PATCH",
      body: { sha: newCommit.sha, force: false },
    });

    return jsonResponse({
      ok: true,
      slug,
      postUrl: `/posts/${slug}/`,
      mapUrl: lat !== null && lng !== null ? `/map/?place=${slug}` : "/map/",
      commitSha: newCommit.sha.slice(0, 7),
      imageCount: cleanImages.length,
    });
  } catch (err) {
    console.error("Mobile publish error:", err);
    return jsonResponse(
      {
        ok: false,
        error: err?.message || "블로그 발행 중 오류가 발생했습니다.",
      },
      500
    );
  }
}
