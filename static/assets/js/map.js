/* ==========================================================================
   미식여정 (Foodie Travel) — Interactive Map Controller
   Leaflet + OpenStreetMap (Free, no API key required)
   ========================================================================== */

(function () {
  "use strict";

  const mapEl = document.getElementById("travel-map");
  if (!mapEl || typeof L === "undefined") return;

  const places = window.FOODIE_PLACES || [];
  const defaultCfg = window.FOODIE_MAP_DEFAULT || { lat: 34.68, lng: 135.5023, zoom: 13 };

  /* Tile Layers: Both 100% free OpenStreetMap data */
  const tileMinimal = L.tileLayer(
    "https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png",
    {
      attribution:
        '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a> &copy; <a href="https://carto.com/attributions" target="_blank" rel="noopener">CARTO</a>',
      subdomains: "abcd",
      maxZoom: 19,
    }
  );

  const tileStandard = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    attribution:
      '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a> contributors',
    maxZoom: 19,
  });

  const map = L.map("travel-map", {
    center: [defaultCfg.lat, defaultCfg.lng],
    zoom: defaultCfg.zoom,
    zoomControl: true,
    layers: [tileMinimal],
  });

  /* Tile Style Switcher */
  let usingMinimal = true;
  const tileToggleBtn = document.getElementById("tile-toggle");
  if (tileToggleBtn) {
    tileToggleBtn.addEventListener("click", () => {
      if (usingMinimal) {
        map.removeLayer(tileMinimal);
        tileStandard.addTo(map);
        tileToggleBtn.textContent = "미니멀 지도 보기";
      } else {
        map.removeLayer(tileStandard);
        tileMinimal.addTo(map);
        tileToggleBtn.textContent = "기본 OSM 지도 보기";
      }
      usingMinimal = !usingMinimal;
    });
  }

  /* Helpers */
  function categoryClass(cat) {
    if (cat === "맛집") return "food";
    if (cat === "카페") return "cafe";
    return "travel";
  }

  function escapeHtml(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function createPinIcon(place, isActive) {
    const cls = categoryClass(place.category);
    const label =
      place.rating != null
        ? `<span class="custom-pin__star">&#9733;</span> ${Number(place.rating).toFixed(1)}`
        : escapeHtml(place.category || "장소");

    return L.divIcon({
      className: "custom-pin-wrapper",
      html: `<div class="custom-pin custom-pin--${cls} ${isActive ? "is-active" : ""}">${label}</div>`,
      iconSize: [0, 0],
      iconAnchor: [0, 0],
      popupAnchor: [0, -34],
    });
  }

  function buildPopupHtml(place) {
    const ratingHtml =
      place.rating != null
        ? `<span style="color:#18181b;font-weight:700;"><span style="color:#f59e0b;">&#9733;</span> ${Number(
            place.rating
          ).toFixed(1)}</span>`
        : `<span>${escapeHtml(place.category)}</span>`;

    const imgHtml = place.cover
      ? `<img class="map-popup__img" src="${escapeHtml(place.cover)}" alt="${escapeHtml(
          place.place || place.title
        )}" loading="lazy" />`
      : "";

    return `
      <div class="map-popup">
        ${imgHtml}
        <div class="map-popup__body">
          <div class="map-popup__meta">
            <span>${escapeHtml(place.city)} · ${escapeHtml(place.category)}</span>
            ${ratingHtml}
          </div>
          <h3 class="map-popup__title">${escapeHtml(place.place || place.title)}</h3>
          <p class="map-popup__summary">${escapeHtml(place.verdict || place.summary || place.title)}</p>
          <a class="map-popup__cta" href="${escapeHtml(place.url)}">후기 자세히 보기 &rarr;</a>
        </div>
      </div>
    `;
  }

  /* State */
  let activeCity = "all";
  let activeCategory = "all";
  let selectedSlug = null;

  const markerMap = new Map();
  const layerGroup = L.layerGroup().addTo(map);
  const listEl = document.getElementById("place-list");
  const countEl = document.getElementById("map-count");

  function selectPlace(slug, shouldFly) {
    selectedSlug = slug;

    markerMap.forEach(({ marker, place }, key) => {
      const active = key === slug;
      marker.setIcon(createPinIcon(place, active));
      marker.setZIndexOffset(active ? 500 : 0);
    });

    if (listEl) {
      Array.from(listEl.querySelectorAll(".place-item")).forEach((item) => {
        const isSel = item.dataset.slug === slug;
        item.classList.toggle("is-selected", isSel);
        if (isSel) {
          item.scrollIntoView({ behavior: "smooth", block: "nearest" });
        }
      });
    }

    const entry = markerMap.get(slug);
    if (entry) {
      if (shouldFly) {
        map.flyTo([entry.place.lat, entry.place.lng], Math.max(map.getZoom(), 15), {
          duration: 0.65,
        });
      }
      entry.marker.openPopup();
    }
  }

  function renderPlaces(fitView) {
    layerGroup.clearLayers();
    markerMap.clear();

    const filtered = places.filter((p) => {
      const matchCity = activeCity === "all" || p.city === activeCity;
      const matchCat = activeCategory === "all" || p.category === activeCategory;
      return matchCity && matchCat;
    });

    if (countEl) {
      countEl.textContent = `${filtered.length}곳의 장소`;
    }

    if (listEl) {
      if (filtered.length === 0) {
        listEl.innerHTML =
          '<div class="empty-state">선택한 조건에 해당하는 방문 장소가 아직 없습니다.</div>';
      } else {
        listEl.innerHTML = filtered
          .map((p) => {
            const ratingHtml =
              p.rating != null
                ? `<span class="place-item__rating"><svg viewBox="0 0 24 24" fill="currentColor"><path d="M12 2l3.09 6.26L22 9.27l-5 4.87 1.18 6.88L12 17.77l-6.18 3.25L7 14.14 2 9.27l6.91-1.01L12 2z"/></svg>${Number(
                    p.rating
                  ).toFixed(1)}</span>`
                : `<span class="place-item__meta">${escapeHtml(p.date)}</span>`;

            return `
              <div class="place-item ${selectedSlug === p.slug ? "is-selected" : ""}" data-slug="${escapeHtml(
              p.slug
            )}" role="button" tabindex="0">
                <img class="place-item__thumb" src="${escapeHtml(
                  p.cover || ""
                )}" alt="${escapeHtml(p.place || p.title)}" loading="lazy" />
                <div class="place-item__info">
                  <div class="place-item__meta">
                    <span>${escapeHtml(p.city)}</span>
                    <span>&middot;</span>
                    <span>${escapeHtml(p.category)}</span>
                  </div>
                  <h3 class="place-item__name">${escapeHtml(p.place || p.title)}</h3>
                  <p class="place-item__sub">${escapeHtml(p.verdict || p.summary || p.address || "")}</p>
                  <div class="place-item__bottom">
                    ${ratingHtml}
                    <a class="place-item__post-link" href="${escapeHtml(p.url)}" onclick="event.stopPropagation()">글 읽기 &rarr;</a>
                  </div>
                </div>
              </div>
            `;
          })
          .join("");

        Array.from(listEl.querySelectorAll(".place-item")).forEach((el) => {
          const activate = () => selectPlace(el.dataset.slug, true);
          el.addEventListener("click", activate);
          el.addEventListener("keydown", (e) => {
            if (e.key === "Enter" || e.key === " ") {
              e.preventDefault();
              activate();
            }
          });
        });
      }
    }

    const latLngs = [];
    filtered.forEach((p) => {
      const marker = L.marker([p.lat, p.lng], {
        icon: createPinIcon(p, selectedSlug === p.slug),
      }).addTo(layerGroup);

      marker.bindPopup(buildPopupHtml(p), {
        maxWidth: 260,
        minWidth: 240,
        closeButton: true,
      });

      marker.on("click", () => {
        selectPlace(p.slug, false);
      });

      markerMap.set(p.slug, { marker, place: p });
      latLngs.push([p.lat, p.lng]);
    });

    if (fitView && latLngs.length > 0) {
      if (latLngs.length === 1) {
        map.setView(latLngs[0], 15);
      } else {
        map.fitBounds(L.latLngBounds(latLngs), { padding: [52, 52], maxZoom: 15 });
      }
    }
  }

  /* Filter Buttons */
  const cityBtns = Array.from(document.querySelectorAll("[data-map-city]"));
  const catBtns = Array.from(document.querySelectorAll("[data-map-category]"));

  cityBtns.forEach((btn) => {
    btn.addEventListener("click", () => {
      activeCity = btn.dataset.mapCity;
      cityBtns.forEach((b) => b.classList.toggle("is-active", b === btn));
      renderPlaces(true);
    });
  });

  catBtns.forEach((btn) => {
    btn.addEventListener("click", () => {
      activeCategory = btn.dataset.mapCategory;
      catBtns.forEach((b) => b.classList.toggle("is-active", b === btn));
      renderPlaces(true);
    });
  });

  /* Initial Render + Deep Link (?place=slug) */
  renderPlaces(true);

  const params = new URLSearchParams(window.location.search);
  const initialPlace = params.get("place");
  if (initialPlace && markerMap.has(initialPlace)) {
    setTimeout(() => selectPlace(initialPlace, true), 250);
  }
})();
