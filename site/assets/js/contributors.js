(function () {
  "use strict";
  const canvas = document.getElementById("community-canvas");
  const dataEl = document.getElementById("contributors-data");
  if (!canvas || !dataEl) return;
  let data;
  try { data = JSON.parse(dataEl.textContent); } catch (error) { return; }
  const people = (data.contributors || []).filter(function (person) { return !person.is_bot; });
  if (!people.length) return;
  const ctx = canvas.getContext("2d");
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
  const colors = ["#6aa9ff", "#4cd6e8", "#3ddc97", "#9488ff", "#f4be5e"];
  let width = 0, height = 0, dpr = 1, nodes = [], images = [], visible = true, running = false;

  function setup() {
    dpr = Math.min(window.devicePixelRatio || 1, 2);
    const rect = canvas.getBoundingClientRect();
    width = Math.max(280, rect.width);
    height = Math.max(260, rect.height);
    canvas.width = Math.round(width * dpr);
    canvas.height = Math.round(height * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const cx = width / 2, cy = height / 2;
    const maxR = Math.min(width, height) * 0.36;
    nodes = people.map(function (person, i) {
      const ring = i % 3;
      const angle = (i / people.length) * Math.PI * 2 + ring * 0.55;
      const radius = maxR * (0.42 + ring * 0.29);
      return {
        person: person,
        baseX: cx + Math.cos(angle) * radius,
        baseY: cy + Math.sin(angle) * radius * 0.78,
        x: cx, y: cy,
        phase: i * 1.31,
        r: ring === 0 ? 17 : 13,
        color: colors[i % colors.length]
      };
    });
  }

  people.forEach(function (person, i) {
    const img = new Image();
    img.crossOrigin = "anonymous";
    img.onload = function () { images[i] = img; if (reduceMotion.matches) drawStatic(); };
    img.onerror = function () { images[i] = null; };
    img.src = person.avatar_url + (person.avatar_url.includes("?") ? "&" : "?") + "s=96";
  });

  function draw(time) {
    if (!running) return;
    ctx.clearRect(0, 0, width, height);
    const t = time * 0.00012;
    const cx = width / 2, cy = height / 2;
    nodes.forEach(function (node, i) {
      node.x = node.baseX + Math.sin(t + node.phase) * 9;
      node.y = node.baseY + Math.cos(t * 0.8 + node.phase) * 7;
    });
    // Soft connecting lines between neighbouring contributors.
    for (let i = 0; i < nodes.length; i++) {
      for (let j = i + 1; j < nodes.length; j++) {
        const a = nodes[i], b = nodes[j];
        const dx = a.x - b.x, dy = a.y - b.y;
        const dist = Math.sqrt(dx * dx + dy * dy);
        if (dist < Math.min(width, height) * 0.42) {
          ctx.strokeStyle = "rgba(106,169,255," + (0.18 * (1 - dist / (Math.min(width, height) * 0.42))).toFixed(3) + ")";
          ctx.lineWidth = 1;
          ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.stroke();
        }
      }
    }
    // Central StreamKit signal node.
    const pulse = 3 + Math.sin(t * 6) * 1.2;
    const grad = ctx.createRadialGradient(cx, cy, 0, cx, cy, 90);
    grad.addColorStop(0, "rgba(106,169,255,.32)");
    grad.addColorStop(1, "rgba(106,169,255,0)");
    ctx.fillStyle = grad;
    ctx.beginPath(); ctx.arc(cx, cy, 90, 0, Math.PI * 2); ctx.fill();
    ctx.strokeStyle = "rgba(141,211,255,.7)";
    ctx.lineWidth = 1.4;
    ctx.beginPath(); ctx.arc(cx, cy, 18 + pulse, 0, Math.PI * 2); ctx.stroke();
    ctx.fillStyle = "#f4f8ff";
    ctx.font = "700 11px Inter, system-ui, sans-serif";
    ctx.textAlign = "center"; ctx.textBaseline = "middle";
    ctx.fillText("SK", cx, cy + 0.5);

    nodes.forEach(function (node, i) {
      const img = images[i];
      ctx.save();
      ctx.beginPath(); ctx.arc(node.x, node.y, node.r, 0, Math.PI * 2); ctx.closePath();
      ctx.fillStyle = "#131d2c"; ctx.fill();
      ctx.save();
      ctx.clip();
      if (img && img.complete && img.naturalWidth) {
        const size = node.r * 2;
        ctx.drawImage(img, node.x - node.r, node.y - node.r, size, size);
      } else {
        ctx.fillStyle = node.color;
        ctx.globalAlpha = 0.85;
        ctx.font = "700 " + Math.round(node.r * 0.8) + "px Inter, system-ui, sans-serif";
        ctx.textAlign = "center"; ctx.textBaseline = "middle";
        ctx.fillText((node.person.login || "?").slice(0, 1).toUpperCase(), node.x, node.y + 1);
      }
      ctx.restore();
      ctx.lineWidth = 1.5;
      ctx.strokeStyle = node.color;
      ctx.globalAlpha = 0.85;
      ctx.stroke();
      ctx.restore();
    });
    requestAnimationFrame(draw);
  }

  function start() {
    if (running || !visible) return;
    running = true;
    requestAnimationFrame(function (time) {
      if (reduceMotion.matches) {
        // Draw one static frame without scheduling another one.
        const wasRunning = running;
        running = true;
        drawStatic();
        running = wasRunning && !reduceMotion.matches;
        return;
      }
      draw(time);
    });
  }
  function drawStatic() {
    ctx.clearRect(0, 0, width, height);
    const cx = width / 2, cy = height / 2;
    nodes.forEach(function (node) { node.x = node.baseX; node.y = node.baseY; });
    for (let i = 0; i < nodes.length; i++) {
      for (let j = i + 1; j < nodes.length; j++) {
        const a = nodes[i], b = nodes[j];
        const dist = Math.hypot(a.x - b.x, a.y - b.y);
        if (dist < Math.min(width, height) * 0.42) {
          ctx.strokeStyle = "rgba(106,169,255,.14)";
          ctx.lineWidth = 1;
          ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.stroke();
        }
      }
    }
    const grad = ctx.createRadialGradient(cx, cy, 0, cx, cy, 90);
    grad.addColorStop(0, "rgba(106,169,255,.3)"); grad.addColorStop(1, "rgba(106,169,255,0)");
    ctx.fillStyle = grad; ctx.beginPath(); ctx.arc(cx, cy, 90, 0, Math.PI * 2); ctx.fill();
    ctx.strokeStyle = "rgba(141,211,255,.7)"; ctx.lineWidth = 1.4;
    ctx.beginPath(); ctx.arc(cx, cy, 22, 0, Math.PI * 2); ctx.stroke();
    ctx.fillStyle = "#f4f8ff"; ctx.font = "700 11px Inter, system-ui, sans-serif"; ctx.textAlign = "center"; ctx.textBaseline = "middle";
    ctx.fillText("SK", cx, cy + 0.5);
    nodes.forEach(function (node, i) {
      const img = images[i];
      ctx.save(); ctx.beginPath(); ctx.arc(node.x, node.y, node.r, 0, Math.PI * 2); ctx.closePath();
      ctx.fillStyle = "#131d2c"; ctx.fill(); ctx.save(); ctx.clip();
      if (img && img.complete && img.naturalWidth) ctx.drawImage(img, node.x - node.r, node.y - node.r, node.r * 2, node.r * 2);
      else {
        ctx.fillStyle = node.color; ctx.globalAlpha = .85; ctx.font = "700 " + Math.round(node.r * .8) + "px Inter, system-ui, sans-serif";
        ctx.textAlign = "center"; ctx.textBaseline = "middle";
        ctx.fillText((node.person.login || "?").slice(0, 1).toUpperCase(), node.x, node.y + 1);
      }
      ctx.restore(); ctx.lineWidth = 1.5; ctx.strokeStyle = node.color; ctx.globalAlpha = .85; ctx.stroke(); ctx.restore();
    });
  }

  function stop() { running = false; }
  function startLoop() {
    if (running || !visible || reduceMotion.matches) return;
    running = true;
    requestAnimationFrame(draw);
  }
  setup();
  if (reduceMotion.matches) {
    drawStatic();
  } else {
    startLoop();
  }
  window.addEventListener("resize", function () {
    setup();
    if (reduceMotion.matches) drawStatic();
  }, { passive: true });
  if ("IntersectionObserver" in window) {
    new IntersectionObserver(function (entries) {
      visible = entries[0].isIntersecting;
      if (visible) startLoop(); else stop();
    }, { threshold: 0 }).observe(canvas);
  }
  document.addEventListener("visibilitychange", function () {
    if (document.hidden) stop(); else startLoop();
  });
  document.fonts && document.fonts.ready.then(function () {
    if (reduceMotion.matches) drawStatic();
  });
})();
