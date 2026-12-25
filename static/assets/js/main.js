/* ==========================================================================
   미식여정 (Foodie Travel) — Interactive UI Helpers
   Home filtering, live search, reading progress bar, and photo lightbox
   ========================================================================== */

(function () {
  "use strict";

  /* 1. Home Page Category / City Filters & Live Search */
  const grid = document.getElementById("posts-grid");
  if (grid) {
    const cards = Array.from(grid.querySelectorAll(".post-card"));
    const categoryBtns = Array.from(document.querySelectorAll("[data-filter-category]"));
    const cityBtns = Array.from(document.querySelectorAll("[data-filter-city]"));
    const searchInput = document.getElementById("post-search");
    const countEl = document.getElementById("posts-count");
    const emptyEl = document.getElementById("posts-empty");

    let activeCategory = "all";
    let activeCity = "all";
    let searchQuery = "";

    function applyFilters() {
      let visibleCount = 0;
      const q = searchQuery.trim().toLowerCase();

      cards.forEach((card) => {
        const cat = card.dataset.category || "";
        const city = card.dataset.city || "";
        const searchable = (card.dataset.search || "").toLowerCase();

        const matchCat = activeCategory === "all" || cat === activeCategory;
        const matchCity = activeCity === "all" || city === activeCity;
        const matchQuery = !q || searchable.includes(q);

        const show = matchCat && matchCity && matchQuery;
        card.classList.toggle("is-hidden", !show);
        if (show) visibleCount += 1;
      });

      if (countEl) {
        countEl.textContent = `총 ${visibleCount}개의 기록`;
      }
      if (emptyEl) {
        emptyEl.classList.toggle("is-hidden", visibleCount > 0);
      }
    }

    categoryBtns.forEach((btn) => {
      btn.addEventListener("click", () => {
        activeCategory = btn.dataset.filterCategory;
        categoryBtns.forEach((b) => b.classList.toggle("is-active", b === btn));
        applyFilters();
      });
    });

    cityBtns.forEach((btn) => {
      btn.addEventListener("click", () => {
        activeCity = btn.dataset.filterCity;
        cityBtns.forEach((b) => b.classList.toggle("is-active", b === btn));
        applyFilters();
      });
    });

    if (searchInput) {
      searchInput.addEventListener("input", (e) => {
        searchQuery = e.target.value;
        applyFilters();
      });
    }
  }

  /* 2. Reading Progress Bar on Post Detail Page */
  const progressBar = document.getElementById("reading-progress");
  if (progressBar) {
    const updateProgress = () => {
      const scrollTop = window.scrollY;
      const docHeight = document.documentElement.scrollHeight - window.innerHeight;
      const pct = docHeight > 0 ? Math.min(100, Math.max(0, (scrollTop / docHeight) * 100)) : 0;
      progressBar.style.width = `${pct}%`;
    };
    window.addEventListener("scroll", updateProgress, { passive: true });
    updateProgress();
  }

  /* 3. Click-to-Zoom Photo Lightbox on Post Detail Page */
  const articleEl = document.querySelector(".article-wrap");
  if (articleEl) {
    const zoomableImages = Array.from(
      articleEl.querySelectorAll(".article-hero-img img, .prose img")
    );
    if (zoomableImages.length > 0) {
      const lightbox = document.createElement("div");
      lightbox.className = "lightbox";
      lightbox.setAttribute("role", "dialog");
      lightbox.setAttribute("aria-modal", "true");
      lightbox.setAttribute("aria-label", "사진 크게 보기");
      lightbox.innerHTML = `
        <button class="lightbox__close" type="button" aria-label="닫기">&times;</button>
        <img class="lightbox__img" src="" alt="" />
        <div class="lightbox__caption" style="display:none;"></div>
      `;
      document.body.appendChild(lightbox);

      const lbImg = lightbox.querySelector(".lightbox__img");
      const lbCaption = lightbox.querySelector(".lightbox__caption");
      const lbClose = lightbox.querySelector(".lightbox__close");

      const closeLightbox = () => {
        lightbox.classList.remove("is-open");
        document.body.style.overflow = "";
      };

      zoomableImages.forEach((img) => {
        img.addEventListener("click", () => {
          lbImg.src = img.currentSrc || img.src;
          lbImg.alt = img.alt || "";
          const captionText = img.alt && img.alt.trim();
          if (captionText) {
            lbCaption.textContent = captionText;
            lbCaption.style.display = "block";
          } else {
            lbCaption.style.display = "none";
          }
          lightbox.classList.add("is-open");
          document.body.style.overflow = "hidden";
        });
      });

      lbClose.addEventListener("click", closeLightbox);
      lightbox.addEventListener("click", (e) => {
        if (e.target === lightbox) closeLightbox();
      });
      document.addEventListener("keydown", (e) => {
        if (e.key === "Escape" && lightbox.classList.contains("is-open")) {
          closeLightbox();
        }
      });
    }
  }
})();
