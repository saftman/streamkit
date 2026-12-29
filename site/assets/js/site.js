(function () {
  "use strict";
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
  const header = document.querySelector("[data-site-header]");
  const toggle = document.querySelector(".nav-toggle");
  const nav = document.getElementById("primary-nav");

  function closeNav() {
    if (!toggle || !nav) return;
    toggle.setAttribute("aria-expanded", "false");
    toggle.setAttribute("aria-label", "Open navigation menu");
    nav.classList.remove("is-open");
  }
  if (toggle && nav) {
    toggle.addEventListener("click", function () {
      const open = toggle.getAttribute("aria-expanded") === "true";
      toggle.setAttribute("aria-expanded", String(!open));
      toggle.setAttribute("aria-label", open ? "Open navigation menu" : "Close navigation menu");
      nav.classList.toggle("is-open", !open);
    });
    nav.addEventListener("click", function (event) {
      if (event.target.closest("a")) closeNav();
    });
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape") closeNav();
    });
  }

  if (header) {
    const onScroll = function () {
      header.classList.toggle("is-scrolled", window.scrollY > 12);
    };
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
  }

  const page = (location.pathname.split("/").pop() || "index.html").replace(".html", "");
  document.querySelectorAll("[data-nav]").forEach(function (link) {
    if (link.dataset.nav === page) link.setAttribute("aria-current", "page");
  });

  const reveals = document.querySelectorAll(".reveal");
  if ("IntersectionObserver" in window && !reduceMotion.matches) {
    const io = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (entry.isIntersecting) {
          entry.target.classList.add("is-visible");
          io.unobserve(entry.target);
        }
      });
    }, { rootMargin: "0px 0px -8% 0px", threshold: 0.08 });
    reveals.forEach(function (el) { io.observe(el); });
  } else {
    reveals.forEach(function (el) { el.classList.add("is-visible"); });
  }

  // Hero 3D scene: pointer and scroll driven camera, disabled for reduced motion.
  const stage = document.querySelector(".hero-stage");
  const scene = document.querySelector(".scene");
  if (stage && scene && !reduceMotion.matches && window.matchMedia("(hover: hover)").matches) {
    let raf = 0;
    let targetX = 0;
    let targetY = 0;
    stage.addEventListener("pointermove", function (event) {
      const rect = stage.getBoundingClientRect();
      targetX = ((event.clientX - rect.left) / rect.width - 0.5) * 2;
      targetY = ((event.clientY - rect.top) / rect.height - 0.5) * 2;
      if (!raf) raf = requestAnimationFrame(function () {
        raf = 0;
        scene.style.setProperty("--sx", targetX.toFixed(3));
        scene.style.setProperty("--sy", targetY.toFixed(3));
      });
    });
    stage.addEventListener("pointerleave", function () {
      scene.style.setProperty("--sx", "0");
      scene.style.setProperty("--sy", "0");
    });
  }
  if (scene && !reduceMotion.matches) {
    let ticking = false;
    window.addEventListener("scroll", function () {
      if (ticking) return;
      ticking = true;
      requestAnimationFrame(function () {
        const offset = Math.max(-1, Math.min(1, window.scrollY / 700));
        scene.style.setProperty("--scroll", offset.toFixed(3));
        ticking = false;
      });
    }, { passive: true });
  }

  // Lightweight ambient particle field behind the hero (pauses offscreen).
  const canvas = document.getElementById("hero-canvas");
  if (canvas && !reduceMotion.matches) {
    const ctx = canvas.getContext("2d");
    let width = 0, height = 0, dpr = 1, points = [], visible = true, running = false, frame = 0;
    const pointer = { x: 0.5, y: 0.5 };
    function resize() {
      dpr = Math.min(window.devicePixelRatio || 1, 1.5);
      const rect = canvas.getBoundingClientRect();
      width = rect.width; height = rect.height;
      canvas.width = Math.round(width * dpr);
      canvas.height = Math.round(height * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      const count = width < 600 ? 20 : 38;
      points = Array.from({ length: count }, function (_, i) {
        return {
          x: (i * 73.13) % width,
          y: (i * 41.77) % height,
          r: 0.7 + (i % 4) * 0.45,
          vx: ((i % 5) - 2) * 0.045,
          vy: ((i % 3) - 1) * 0.035,
          hue: i % 3
        };
      });
    }
    function draw() {
      if (!running) return;
      frame += 1;
      ctx.clearRect(0, 0, width, height);
      for (let i = 0; i < points.length; i++) {
        const p = points[i];
        p.x += p.vx; p.y += p.vy;
        if (p.x < 0) p.x = width; if (p.x > width) p.x = 0;
        if (p.y < 0) p.y = height; if (p.y > height) p.y = 0;
        const px = p.x + (pointer.x - 0.5) * 10;
        const py = p.y + (pointer.y - 0.5) * 10;
        for (let j = i + 1; j < points.length; j++) {
          const q = points[j];
          const dx = px - q.x, dy = py - q.y;
          const d2 = dx * dx + dy * dy;
          if (d2 < 14500) {
            ctx.strokeStyle = "rgba(106,169,255," + (0.11 * (1 - d2 / 14500)).toFixed(3) + ")";
            ctx.lineWidth = 1;
            ctx.beginPath(); ctx.moveTo(px, py); ctx.lineTo(q.x, q.y); ctx.stroke();
          }
        }
        ctx.fillStyle = p.hue === 0 ? "rgba(106,169,255,.6)" : p.hue === 1 ? "rgba(76,214,232,.45)" : "rgba(61,220,151,.4)";
        ctx.beginPath(); ctx.arc(px, py, p.r, 0, Math.PI * 2); ctx.fill();
      }
      requestAnimationFrame(draw);
    }
    function start() { if (!running && visible) { running = true; requestAnimationFrame(draw); } }
    function stop() { running = false; }
    resize();
    start();
    window.addEventListener("resize", resize, { passive: true });
    if (stage) {
      stage.addEventListener("pointermove", function (event) {
        const rect = stage.getBoundingClientRect();
        pointer.x = (event.clientX - rect.left) / rect.width;
        pointer.y = (event.clientY - rect.top) / rect.height;
      });
    }
    if ("IntersectionObserver" in window) {
      new IntersectionObserver(function (entries) {
        visible = entries[0].isIntersecting;
        if (visible) start(); else stop();
      }, { threshold: 0 }).observe(canvas);
    }
    document.addEventListener("visibilitychange", function () {
      if (document.hidden) stop(); else start();
    });
  }

  // Sticky story: activate one step and one annotation panel at a time.
  const story = document.querySelector("[data-story]");
  if (story) {
    const steps = Array.from(story.querySelectorAll("[data-step]"));
    const panels = Array.from(story.querySelectorAll("[data-panel]"));
    function setStep(id) {
      steps.forEach(function (step) { step.classList.toggle("is-active", step.dataset.step === id); });
      panels.forEach(function (panel) { panel.classList.toggle("is-active", panel.dataset.panel === id); });
    }
    const initial = steps.find(function (step) { return step.dataset.default === "true"; }) || steps[0];
    if (initial) setStep(initial.dataset.step);
    if ("IntersectionObserver" in window && window.matchMedia("(min-width: 901px)").matches) {
      const storyObserver = new IntersectionObserver(function (entries) {
        entries.forEach(function (entry) {
          if (entry.isIntersecting && entry.intersectionRatio > 0.55) setStep(entry.target.dataset.step);
        });
      }, { rootMargin: "-28% 0px -28% 0px", threshold: [0.55, 0.75] });
      steps.forEach(function (step) { storyObserver.observe(step); });
    }
  }

  // Load the real demo iframe only when requested, keeping the initial page light.
  const poster = document.querySelector("[data-demo-poster]");
  if (poster) {
    poster.addEventListener("click", function () {
      const frame = poster.parentElement.querySelector("iframe[data-src]");
      if (!frame) return;
      frame.src = frame.dataset.src;
      frame.hidden = false;
      poster.classList.add("is-hidden");
      frame.addEventListener("load", function () {
        const focusable = frame.contentWindow && frame.contentWindow.document.querySelector("main");
        if (focusable) frame.contentWindow.focus();
      }, { once: true });
    });
  }

  // Documentation filter (search + category buttons).
  const filterRoot = document.querySelector("[data-filter-root]");
  if (filterRoot) {
    const filterScope = filterRoot.closest(".container") || filterRoot;
    const input = filterScope.querySelector("[data-filter-input]");
    const buttons = Array.from(filterScope.querySelectorAll("[data-filter]"));
    const items = Array.from(filterRoot.querySelectorAll("[data-doc]"));
    let category = "all";
    function apply() {
      const query = (input ? input.value : "").trim().toLowerCase();
      items.forEach(function (item) {
        const matchCat = category === "all" || item.dataset.category === category;
        const matchText = !query || item.textContent.toLowerCase().includes(query);
        item.classList.toggle("is-hidden", !(matchCat && matchText));
      });
      const visible = items.filter(function (item) { return !item.classList.contains("is-hidden"); }).length;
      const empty = filterRoot.querySelector("[data-filter-empty]");
      if (empty) empty.hidden = visible !== 0;
    }
    if (input) input.addEventListener("input", apply);
    buttons.forEach(function (button) {
      button.addEventListener("click", function () {
        category = button.dataset.filter;
        buttons.forEach(function (b) { b.classList.toggle("is-active", b === button); b.setAttribute("aria-pressed", String(b === button)); });
        apply();
      });
    });
    apply();
  }
})();
