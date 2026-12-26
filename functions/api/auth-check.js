/**
 * Cloudflare Pages Function: POST /api/auth-check
 * Verifies the owner's secret WRITE_PIN against Cloudflare Pages environment variable.
 */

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

export async function onRequestPost(context) {
  const { request, env } = context;

  if (!env.WRITE_PIN || !env.GITHUB_TOKEN) {
    return jsonResponse(
      {
        ok: false,
        code: "NOT_CONFIGURED",
        error:
          "Cloudflare Pages 환경변수(WRITE_PIN, GITHUB_TOKEN)가 아직 설정되지 않았습니다.",
      },
      503
    );
  }

  let payload;
  try {
    payload = await request.json();
  } catch {
    return jsonResponse({ ok: false, error: "잘못된 요청 형식입니다." }, 400);
  }

  const pin = String(payload?.pin || "").trim();
  if (!pin || !(await timingSafeEqual(pin, String(env.WRITE_PIN).trim()))) {
    return jsonResponse({ ok: false, error: "비밀번호(PIN)가 올바르지 않습니다." }, 401);
  }

  return jsonResponse({ ok: true });
}
