/* ==========================================================================
   미식여정 (Foodie Travel) — Mobile Quick-Writer (/write/)
   In-browser 1200px WebP(80%) compression, star rating touch UI,
   one-tap GPS + draggable Leaflet pin, and atomic Cloudflare Pages publish
   ========================================================================== */

(function () {
  "use strict";

  const MAX_WIDTH = 1200;
  const WEBP_QUALITY = 0.8;
  const MAX_PHOTOS = 10;
  const PIN_STORAGE_KEY = "foodie_write_pin_v1";
  const DRAFT_STORAGE_KEY = "foodie_write_draft_v1";

  const CITY_COORDS = {
    오사카: [34.6687, 135.5013],
    교토: [35.0116, 135.7681],
    도쿄: [35.6762, 139.6503],
    후쿠오카: [33.5902, 130.4017],
    서울: [37.5665, 126.978],
    부산: [35.1796, 129.0756],
    제주: [33.4996, 126.5312],
  };

  /* DOM Elements */
  const lockScreen = document.getElementById("write-lock");
  const editorScreen = document.getElementById("write-editor");
  const pinForm = document.getElementById("pin-form");
  const pinInput = document.getElementById("pin-input");
  const pinRemember = document.getElementById("pin-remember");
  const pinError = document.getElementById("pin-error");
  const pinSubmitBtn = document.getElementById("pin-submit");
  const logoutBtn = document.getElementById("write-logout");

  const postForm = document.getElementById("post-form");
  const photoInput = document.getElementById("photo-input");
  const photoGrid = document.getElementById("photo-grid");
  const photoStats = document.getElementById("photo-stats");

  const catBtns = Array.from(document.querySelectorAll("[data-write-cat]"));
  const ratingSection = document.getElementById("rating-section");
  const ratingLabel = document.getElementById("rating-label");
  const ratingEnabled = document.getElementById("rating-enabled");
  const ratingBoxInner = document.getElementById("rating-box-inner");
  const ratingSlider = document.getElementById("rating-slider");
  const ratingStarsEl = document.getElementById("rating-stars");
  const ratingDisplay = document.getElementById("rating-display");
  const ratingPresetBtns = Array.from(document.querySelectorAll("[data-rating-preset]"));

  const placeLabel = document.getElementById("place-label");
  const menuLabel = document.getElementById("menu-label");
  const priceLabel = document.getElementById("price-label");

  const cityChips = Array.from(document.querySelectorAll("[data-city-chip]"));
  const cityInput = document.getElementById("field-city");
  const placeInput = document.getElementById("field-place");
  const titleInput = document.getElementById("field-title");
  const verdictInput = document.getElementById("field-verdict");
  const bodyInput = document.getElementById("field-body");
  const menuInput = document.getElementById("field-menu");
  const priceInput = document.getElementById("field-price");
  const addressInput = document.getElementById("field-address");
  const tagsInput = document.getElementById("field-tags");
  const dateInput = document.getElementById("field-date");
  const latInput = document.getElementById("field-lat");
  const lngInput = document.getElementById("field-lng");

  const gpsBtn = document.getElementById("gps-btn");
  const gpsStatus = document.getElementById("gps-status");
  const mapPreviewWrap = document.getElementById("write-map-wrap");
  const publishBtn = document.getElementById("publish-btn");
  const publishError = document.getElementById("publish-error");
  const successBox = document.getElementById("publish-success");
  const successPostLink = document.getElementById("success-post-link");
  const successMapLink = document.getElementById("success-map-link");
  const successCountdown = document.getElementById("success-countdown");
  const newPostBtn = document.getElementById("new-post-btn");

  if (!lockScreen || !editorScreen) return;

  /* State */
  let activePin = "";
  let activeCategory = "맛집";
  let activeRating = 4.5;
  let photos = []; // { id, previewUrl, base64, origBytes, webpBytes, width, height }
  let pinMap = null;
  let pinMarker = null;

  /* Default today's date (KST/JST UTC+9) */
  function getTodayLocal() {
    const d = new Date(Date.now() + 9 * 60 * 60 * 1000);
    return d.toISOString().slice(0, 10);
  }
  if (dateInput && !dateInput.value) {
    dateInput.value = getTodayLocal();
  }

  /* ========================================================================
     1. PIN Authentication
     ======================================================================== */
  function showEditor() {
    lockScreen.classList.add("is-hidden");
    editorScreen.classList.remove("is-hidden");
    restoreDraft();
    renderStars(activeRating);
  }

  function showLock() {
    activePin = "";
    localStorage.removeItem(PIN_STORAGE_KEY);
    editorScreen.classList.add("is-hidden");
    lockScreen.classList.remove("is-hidden");
    pinInput.value = "";
    pinInput.focus();
  }

  async function verifyPin(pin) {
    const res = await fetch("/api/auth-check", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ pin }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok || !data.ok) {
      throw new Error(data.error || `인증 실패 (${res.status})`);
    }
    return true;
  }

  // Auto-unlock if saved PIN exists
  const savedPin = localStorage.getItem(PIN_STORAGE_KEY);
  if (savedPin) {
    pinSubmitBtn.disabled = true;
    pinSubmitBtn.textContent = "자동 로그인 확인 중...";
    verifyPin(savedPin)
      .then(() => {
        activePin = savedPin;
        showEditor();
      })
      .catch(() => {
        localStorage.removeItem(PIN_STORAGE_KEY);
      })
      .finally(() => {
        pinSubmitBtn.disabled = false;
        pinSubmitBtn.textContent = "잠금 해제";
      });
  }

  pinForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const pin = pinInput.value.trim();
    if (!pin) return;

    pinError.classList.add("is-hidden");
    pinSubmitBtn.disabled = true;
    pinSubmitBtn.textContent = "확인 중...";

    try {
      await verifyPin(pin);
      activePin = pin;
      if (pinRemember.checked) {
        localStorage.setItem(PIN_STORAGE_KEY, pin);
      }
      showEditor();
    } catch (err) {
      pinError.textContent = err.message;
      pinError.classList.remove("is-hidden");
    } finally {
      pinSubmitBtn.disabled = false;
      pinSubmitBtn.textContent = "잠금 해제";
    }
  });

  if (logoutBtn) {
    logoutBtn.addEventListener("click", showLock);
  }

  /* ========================================================================
     2. In-Browser 1200px WebP (80%) Photo Compression
     ======================================================================== */
  function formatKB(bytes) {
    if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)}MB`;
    return `${Math.round(bytes / 1024)}KB`;
  }

  async function compressImageToWebP(file) {
    let source;
    let width;
    let height;

    if (typeof createImageBitmap === "function") {
      source = await createImageBitmap(file, { imageOrientation: "from-image" });
      width = source.width;
      height = source.height;
    } else {
      const dataUrl = await new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(reader.result);
        reader.onerror = reject;
        reader.readAsDataURL(file);
      });
      source = await new Promise((resolve, reject) => {
        const img = new Image();
        img.onload = () => resolve(img);
        img.onerror = reject;
        img.src = dataUrl;
      });
      width = source.naturalWidth;
      height = source.naturalHeight;
    }

    let targetW = width;
    let targetH = height;
    if (width > MAX_WIDTH) {
      targetW = MAX_WIDTH;
      targetH = Math.max(1, Math.round(height * (MAX_WIDTH / width)));
    }

    const canvas = document.createElement("canvas");
    canvas.width = targetW;
    canvas.height = targetH;
    const ctx = canvas.getContext("2d");
    ctx.drawImage(source, 0, 0, targetW, targetH);

    if (typeof source.close === "function") {
      source.close();
    }

    const blob = await new Promise((resolve, reject) => {
      canvas.toBlob(
        (b) => (b ? resolve(b) : reject(new Error("WebP 변환 실패"))),
        "image/webp",
        WEBP_QUALITY
      );
    });

    const dataUrl = await new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result);
      reader.onerror = reject;
      reader.readAsDataURL(blob);
    });

    const base64 = String(dataUrl).split(",")[1] || "";
    const previewUrl = URL.createObjectURL(blob);

    return {
      id: `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
      previewUrl,
      base64,
      origBytes: file.size,
      webpBytes: blob.size,
      width: targetW,
      height: targetH,
    };
  }

  function renderPhotos() {
    photoGrid.innerHTML = "";
    let totalOrig = 0;
    let totalWebp = 0;

    photos.forEach((p, idx) => {
      totalOrig += p.origBytes;
      totalWebp += p.webpBytes;

      const card = document.createElement("div");
      card.className = "write-photo-card";
      card.innerHTML = `
        <img src="${p.previewUrl}" alt="업로드 사진 ${idx + 1}" />
        ${idx === 0 ? '<span class="write-photo-badge">대표</span>' : ""}
        <div class="write-photo-actions">
          ${
            idx > 0
              ? `<button type="button" class="write-photo-btn" data-make-cover="${idx}" title="대표 사진으로">대표</button>`
              : ""
          }
          <button type="button" class="write-photo-btn write-photo-btn--del" data-remove-photo="${idx}" aria-label="삭제">&times;</button>
        </div>
        <div class="write-photo-meta">${p.width}&times;${p.height} · ${formatKB(p.webpBytes)}</div>
      `;
      photoGrid.appendChild(card);
    });

    photoGrid.querySelectorAll("[data-remove-photo]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const idx = Number(btn.dataset.removePhoto);
        const [removed] = photos.splice(idx, 1);
        if (removed?.previewUrl) URL.revokeObjectURL(removed.previewUrl);
        renderPhotos();
      });
    });

    photoGrid.querySelectorAll("[data-make-cover]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const idx = Number(btn.dataset.makeCover);
        const [picked] = photos.splice(idx, 1);
        photos.unshift(picked);
        renderPhotos();
      });
    });

    if (photos.length > 0) {
      const savedPct = totalOrig > 0 ? Math.max(0, Math.round((1 - totalWebp / totalOrig) * 100)) : 0;
      photoStats.textContent = `${photos.length}장 준비 완료 · ${formatKB(totalOrig)} → ${formatKB(
        totalWebp
      )} (${savedPct}% 절감, 1200px WebP)`;
      photoStats.classList.remove("is-hidden");
    } else {
      photoStats.classList.add("is-hidden");
    }
  }

  photoInput.addEventListener("change", async (e) => {
    const files = Array.from(e.target.files || []);
    if (files.length === 0) return;

    const remaining = MAX_PHOTOS - photos.length;
    const toProcess = files.slice(0, remaining);

    photoStats.textContent = `사진 ${toProcess.length}장을 1200px WebP로 압축하는 중...`;
    photoStats.classList.remove("is-hidden");

    for (const file of toProcess) {
      try {
        const compressed = await compressImageToWebP(file);
        photos.push(compressed);
      } catch (err) {
        console.error("Image compression error:", err);
      }
    }

    photoInput.value = "";
    renderPhotos();
  });

  /* ========================================================================
     3. Category, Star Rating & City Chips
     ======================================================================== */
  const STAR_PATH =
    "M12 2.25l2.92 5.92 6.53.95-4.72 4.6 1.11 6.5L12 17.15l-5.84 3.07 1.11-6.5-4.72-4.6 6.53-.95L12 2.25z";

  function renderStars(val) {
    activeRating = Math.max(0.5, Math.min(5.0, Math.round(Number(val) * 2) / 2));
    ratingSlider.value = String(activeRating);
    ratingDisplay.textContent = `${activeRating.toFixed(1)} / 5.0`;

    let html = "";
    for (let i = 0; i < 5; i++) {
      const ratio = Math.max(0, Math.min(1, activeRating - i));
      const pct = Math.round(ratio * 100);
      html += `
        <button type="button" class="write-star-btn" data-star-val="${i + 1}" aria-label="별점 ${i + 1}점">
          <svg viewBox="0 0 24 24">
            <defs>
              <linearGradient id="wstar-${i}" x1="0%" y1="0%" x2="100%" y2="0%">
                <stop offset="${pct}%" stop-color="#f59e0b"/>
                <stop offset="${pct}%" stop-color="#e4e4e7"/>
              </linearGradient>
            </defs>
            <path d="${STAR_PATH}" fill="url(#wstar-${i})"/>
          </svg>
        </button>`;
    }
    ratingStarsEl.innerHTML = html;

    ratingStarsEl.querySelectorAll("[data-star-val]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const clicked = Number(btn.dataset.starVal);
        // Tapping the current full star toggles half-star (-0.5) for effortless mobile control
        const nextVal = activeRating === clicked ? Math.max(0.5, clicked - 0.5) : clicked;
        renderStars(nextVal);
        saveDraft();
      });
    });

    ratingPresetBtns.forEach((b) => {
      b.classList.toggle("is-active", Number(b.dataset.ratingPreset) === activeRating);
    });
  }

  ratingSlider.addEventListener("input", () => {
    renderStars(Number(ratingSlider.value));
    saveDraft();
  });

  ratingPresetBtns.forEach((btn) => {
    btn.addEventListener("click", () => {
      renderStars(Number(btn.dataset.ratingPreset));
      saveDraft();
    });
  });

  const CATEGORY_UI = {
    맛집: {
      ratingLabel: "맛 평가 (별점)",
      defaultRatingOn: true,
      presets: ["★ 5.0 인생맛집", "★ 4.5 강추", "★ 4.0 맛있음", "★ 3.5 무난", "★ 3.0 보통"],
      placeLabel: "식당 / 가게 이름 *",
      placePh: "예: 이치란 라멘 도톤보리점",
      verdictPh: "예: 진한 돈코츠 국물에 비밀소스 3배 조합 최고!",
      bodyPh: "맛, 분위기, 웨이팅 팁 등을 편하게 적어주세요.",
      menuLabel: "추천 메뉴",
      menuPh: "예: 돈코츠 라멘, 반숙 계란",
      priceLabel: "가격대",
      pricePh: "예: 1,200엔",
    },
    카페: {
      ratingLabel: "맛 · 분위기 평가 (별점)",
      defaultRatingOn: true,
      presets: ["★ 5.0 인생카페", "★ 4.5 강추", "★ 4.0 좋음", "★ 3.5 무난", "★ 3.0 보통"],
      placeLabel: "카페 이름 *",
      placePh: "예: 리일로 커피 로스터스",
      verdictPh: "예: 산미가 산뜻한 아이스 핸드드립, 쉬어가기 최고!",
      bodyPh: "커피 맛, 디저트, 좌석 분위기 등을 편하게 적어주세요.",
      menuLabel: "추천 메뉴",
      menuPh: "예: 에티오피아 아이스 드립, 말차 라떼",
      priceLabel: "가격대",
      pricePh: "예: 600~900엔",
    },
    명소: {
      ratingLabel: "방문 만족도 (별점)",
      defaultRatingOn: true,
      presets: ["★ 5.0 필수명소", "★ 4.5 강추", "★ 4.0 만족", "★ 3.5 무난", "★ 3.0 보통"],
      placeLabel: "방문 장소 / 명소 이름 *",
      placePh: "예: 오사카 가이유칸 수족관, 청수사, USJ",
      verdictPh: "예: 고래상어 대형 수조가 압도적! 10시 입장 추천",
      bodyPh: "볼거리, 입장/대기 팁, 사진 잘 나오는 스팟 등을 편하게 적어주세요.",
      menuLabel: "핵심 포인트 · 볼거리",
      menuPh: "예: 태평양 고래상어 수조, 덴포잔 대관람차",
      priceLabel: "입장료 · 비용",
      pricePh: "예: 2,700엔 (또는 주유패스 무료)",
    },
    여행기: {
      ratingLabel: "만족도 (선택 별점)",
      defaultRatingOn: false,
      presets: ["★ 5.0 최고", "★ 4.5 강추", "★ 4.0 좋음", "★ 3.5 무난", "★ 3.0 보통"],
      placeLabel: "장소 / 지역 이름 *",
      placePh: "예: 나카자키초 레트로 골목, 도톤보리 야경",
      verdictPh: "예: 오후 햇살 아래 천천히 걷기 좋았던 골목길",
      bodyPh: "여행 중 느낀 점과 기록하고 싶은 순간을 자유롭게 적어주세요.",
      menuLabel: "핵심 포인트",
      menuPh: "예: 빈티지 숍, 골목 산책",
      priceLabel: "예상 비용",
      pricePh: "예: 무료",
    },
  };

  function syncRatingBoxVisibility() {
    if (!ratingBoxInner || !ratingEnabled) return;
    ratingBoxInner.classList.toggle("is-hidden", !ratingEnabled.checked);
  }

  function setCategory(cat, preserveToggle) {
    activeCategory = CATEGORY_UI[cat] ? cat : "맛집";
    const ui = CATEGORY_UI[activeCategory];
    catBtns.forEach((b) => b.classList.toggle("is-active", b.dataset.writeCat === activeCategory));

    if (ratingLabel) ratingLabel.textContent = ui.ratingLabel;
    if (ratingEnabled && !preserveToggle) {
      ratingEnabled.checked = ui.defaultRatingOn;
    }
    syncRatingBoxVisibility();

    ratingPresetBtns.forEach((btn, i) => {
      if (ui.presets[i]) btn.textContent = ui.presets[i];
    });
    if (placeLabel) placeLabel.textContent = ui.placeLabel;
    if (placeInput) placeInput.placeholder = ui.placePh;
    if (verdictInput) verdictInput.placeholder = ui.verdictPh;
    if (bodyInput) bodyInput.placeholder = ui.bodyPh;
    if (menuLabel) menuLabel.textContent = ui.menuLabel;
    if (menuInput) menuInput.placeholder = ui.menuPh;
    if (priceLabel) priceLabel.textContent = ui.priceLabel;
    if (priceInput) priceInput.placeholder = ui.pricePh;

    saveDraft();
  }

  if (ratingEnabled) {
    ratingEnabled.addEventListener("change", () => {
      syncRatingBoxVisibility();
      saveDraft();
    });
  }

  catBtns.forEach((btn) => {
    btn.addEventListener("click", () => setCategory(btn.dataset.writeCat, false));
  });

  cityChips.forEach((chip) => {
    chip.addEventListener("click", () => {
      const city = chip.dataset.cityChip;
      cityInput.value = city;
      cityChips.forEach((c) => c.classList.toggle("is-active", c === chip));
      // If no GPS yet, move map preview smoothly to city center if already open
      if (!latInput.value && CITY_COORDS[city] && pinMap) {
        const [la, ln] = CITY_COORDS[city];
        showPinOnMap(la, ln);
      }
      saveDraft();
    });
  });

  /* ========================================================================
     4. One-Tap GPS Location + Reverse Geocoding + Draggable Leaflet Pin
     ======================================================================== */
  function showPinOnMap(lat, lng) {
    latInput.value = Number(lat).toFixed(6);
    lngInput.value = Number(lng).toFixed(6);
    mapPreviewWrap.classList.remove("is-hidden");

    if (typeof L === "undefined") return;
    if (!pinMap) {
      pinMap = L.map("write-map", { center: [lat, lng], zoom: 16 });
      L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
        attribution: "&copy; OpenStreetMap contributors",
        maxZoom: 19,
      }).addTo(pinMap);
      pinMarker = L.marker([lat, lng], { draggable: true }).addTo(pinMap);
      pinMarker.on("dragend", () => {
        const pos = pinMarker.getLatLng();
        latInput.value = pos.lat.toFixed(6);
        lngInput.value = pos.lng.toFixed(6);
        gpsStatus.textContent = `핀 위치 조정됨 (${latInput.value}, ${lngInput.value})`;
        saveDraft();
      });
      pinMap.on("click", (ev) => {
        pinMarker.setLatLng(ev.latlng);
        latInput.value = ev.latlng.lat.toFixed(6);
        lngInput.value = ev.latlng.lng.toFixed(6);
        gpsStatus.textContent = `핀 위치 선택됨 (${latInput.value}, ${lngInput.value})`;
        saveDraft();
      });
    } else {
      pinMap.setView([lat, lng], 16);
      pinMarker.setLatLng([lat, lng]);
    }
    setTimeout(() => pinMap && pinMap.invalidateSize(), 120);
  }

  function detectCityFromAddress(addrObj, displayName) {
    const blob = JSON.stringify(addrObj || {}) + " " + (displayName || "");
    const mapping = [
      ["오사카", /오사카|Osaka|大阪/i],
      ["교토", /교토|Kyoto|京都/i],
      ["도쿄", /도쿄|Tokyo|東京/i],
      ["후쿠오카", /후쿠오카|Fukuoka|福岡/i],
      ["서울", /서울|Seoul/i],
      ["부산", /부산|Busan/i],
      ["제주", /제주|Jeju/i],
    ];
    for (const [kr, rx] of mapping) {
      if (rx.test(blob)) return kr;
    }
    return null;
  }

  gpsBtn.addEventListener("click", () => {
    if (!navigator.geolocation) {
      gpsStatus.textContent = "이 브라우저는 GPS 위치를 지원하지 않습니다.";
      return;
    }

    gpsBtn.disabled = true;
    gpsStatus.textContent = "현재 위치(GPS)를 확인하는 중...";

    navigator.geolocation.getCurrentPosition(
      async (pos) => {
        const lat = pos.coords.latitude;
        const lng = pos.coords.longitude;
        showPinOnMap(lat, lng);
        gpsStatus.textContent = `위치 확인 완료! 핀을 드래그해 미세 조정할 수 있습니다.`;
        gpsBtn.disabled = false;

        // Free OpenStreetMap Nominatim reverse geocoding for address & city
        try {
          const url = `https://nominatim.openstreetmap.org/reverse?format=jsonv2&lat=${lat}&lon=${lng}&accept-language=ko`;
          const res = await fetch(url);
          if (res.ok) {
            const data = await res.json();
            if (data.display_name && !addressInput.value.trim()) {
              addressInput.value = data.display_name.split(",").slice(0, 4).join(", ").trim();
            }
            const detected = detectCityFromAddress(data.address, data.display_name);
            if (detected) {
              cityInput.value = detected;
              cityChips.forEach((c) =>
                c.classList.toggle("is-active", c.dataset.cityChip === detected)
              );
            }
          }
        } catch {
          // Optional reverse geocode failure is harmless
        }
        saveDraft();
      },
      (err) => {
        gpsBtn.disabled = false;
        if (err.code === 1) {
          gpsStatus.textContent =
            "위치 권한이 거부되었습니다. 브라우저 설정에서 위치 권한을 허용해 주세요.";
        } else {
          gpsStatus.textContent = "위치를 가져오지 못했습니다. 잠시 후 다시 시도해 주세요.";
        }
      },
      { enableHighAccuracy: true, timeout: 12000, maximumAge: 15000 }
    );
  });

  /* ========================================================================
     5. Draft Auto-Save (Protects Text When Switching Phone Apps)
     ======================================================================== */
  function saveDraft() {
    try {
      const draft = {
        category: activeCategory,
        ratingEnabled: ratingEnabled ? ratingEnabled.checked : true,
        rating: activeRating,
        city: cityInput.value,
        place: placeInput.value,
        title: titleInput.value,
        verdict: verdictInput.value,
        body: bodyInput.value,
        menu: menuInput.value,
        price: priceInput.value,
        address: addressInput.value,
        tags: tagsInput.value,
        date: dateInput.value,
        lat: latInput.value,
        lng: lngInput.value,
      };
      localStorage.setItem(DRAFT_STORAGE_KEY, JSON.stringify(draft));
    } catch {
      // ignore storage quota errors
    }
  }

  function restoreDraft() {
    try {
      const raw = localStorage.getItem(DRAFT_STORAGE_KEY);
      if (!raw) return;
      const d = JSON.parse(raw);
      if (typeof d.ratingEnabled === "boolean" && ratingEnabled) {
        ratingEnabled.checked = d.ratingEnabled;
      }
      if (d.category) setCategory(d.category, typeof d.ratingEnabled === "boolean");
      if (d.rating) renderStars(d.rating);
      if (d.city) cityInput.value = d.city;
      if (d.place) placeInput.value = d.place;
      if (d.title) titleInput.value = d.title;
      if (d.verdict) verdictInput.value = d.verdict;
      if (d.body) bodyInput.value = d.body;
      if (d.menu) menuInput.value = d.menu;
      if (d.price) priceInput.value = d.price;
      if (d.address) addressInput.value = d.address;
      if (d.tags) tagsInput.value = d.tags;
      if (d.date) dateInput.value = d.date;
      if (d.lat && d.lng) showPinOnMap(Number(d.lat), Number(d.lng));
    } catch {
      // ignore
    }
  }

  [
    cityInput,
    placeInput,
    titleInput,
    verdictInput,
    bodyInput,
    menuInput,
    priceInput,
    addressInput,
    tagsInput,
    dateInput,
  ].forEach((el) => {
    if (el) el.addEventListener("input", saveDraft);
  });

  /* ========================================================================
     6. Publish to Cloudflare Pages Function (/api/publish)
     ======================================================================== */
  postForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    publishError.classList.add("is-hidden");

    const place = placeInput.value.trim();
    const title = titleInput.value.trim();
    if (!place && !title) {
      publishError.textContent = "가게 / 장소 이름 또는 글 제목을 입력해 주세요.";
      publishError.classList.remove("is-hidden");
      placeInput.focus();
      return;
    }

    const city = cityInput.value.trim() || "오사카";
    let lat = latInput.value.trim() ? Number(latInput.value.trim()) : null;
    let lng = lngInput.value.trim() ? Number(lngInput.value.trim()) : null;
    if ((lat === null || lng === null) && CITY_COORDS[city]) {
      [lat, lng] = CITY_COORDS[city];
    }

    publishBtn.disabled = true;
    publishBtn.textContent =
      photos.length > 0
        ? `사진 ${photos.length}장과 글을 블로그에 올리는 중...`
        : "블로그에 글을 올리는 중...";

    try {
      const payload = {
        pin: activePin,
        category: activeCategory,
        city,
        place: place || title,
        title: title || `${city} ${place} 방문 기록`,
        rating: ratingEnabled && ratingEnabled.checked ? activeRating : null,
        verdict: verdictInput.value.trim(),
        body: bodyInput.value.trim(),
        menu: menuInput.value.trim(),
        price: priceInput.value.trim(),
        address: addressInput.value.trim(),
        tags: tagsInput.value.trim(),
        date: dateInput.value || getTodayLocal(),
        lat,
        lng,
        images: photos.map((p) => ({ base64: p.base64 })),
      };

      const res = await fetch("/api/publish", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json().catch(() => ({}));

      if (!res.ok || !data.ok) {
        if (res.status === 401) {
          showLock();
        }
        throw new Error(data.error || `발행 실패 (${res.status})`);
      }

      // Clear draft & photos
      localStorage.removeItem(DRAFT_STORAGE_KEY);
      photos.forEach((p) => p.previewUrl && URL.revokeObjectURL(p.previewUrl));
      photos = [];
      renderPhotos();
      postForm.reset();
      dateInput.value = getTodayLocal();
      cityInput.value = city;
      setCategory("맛집");
      renderStars(4.5);

      // Show success banner with countdown
      successPostLink.href = data.postUrl;
      successMapLink.href = data.mapUrl;
      postForm.classList.add("is-hidden");
      successBox.classList.remove("is-hidden");

      let remain = 30;
      successCountdown.textContent = `GitHub 커밋(${data.commitSha}) 완료! 약 ${remain}초 뒤 블로그에 자동 반영됩니다.`;
      const timer = setInterval(() => {
        remain -= 1;
        if (remain <= 0) {
          clearInterval(timer);
          successCountdown.textContent =
            "Cloudflare Pages 배포가 완료되었을 시간입니다! 아래 버튼으로 확인해 보세요.";
        } else {
          successCountdown.textContent = `GitHub 커밋(${data.commitSha}) 완료! 약 ${remain}초 뒤 블로그에 자동 반영됩니다.`;
        }
      }, 1000);
    } catch (err) {
      publishError.textContent = err.message;
      publishError.classList.remove("is-hidden");
    } finally {
      publishBtn.disabled = false;
      publishBtn.textContent = "블로그에 바로 올리기";
    }
  });

  if (newPostBtn) {
    newPostBtn.addEventListener("click", () => {
      successBox.classList.add("is-hidden");
      postForm.classList.remove("is-hidden");
      window.scrollTo({ top: 0, behavior: "smooth" });
    });
  }
})();
