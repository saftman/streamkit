(() => {
  "use strict";

  const params = new URLSearchParams(location.search);
  const fragment = new URLSearchParams(location.hash.replace(/^#/, ""));
  const overlayToken = fragment.get("token") || "";
  const card = document.getElementById("connection-card");
  const title = document.getElementById("connection-title");
  const bitrate = document.getElementById("connection-bitrate");
  const reading = document.getElementById("connection-number");
  const always = params.get("mode") === "always";
  const compact = params.get("style") === "compact";
  const labels = { low: "Low bitrate", offline: "No signal", stable: "Signal stable" };
  const previews = {
    low: { status: "low", bitrate_kbps: 640 },
    offline: { status: "offline", bitrate_kbps: null },
    good: { status: "stable", bitrate_kbps: 3200 },
  };
  const numberFormat = new Intl.NumberFormat("en", { maximumFractionDigits: 0 });
  const settleMs = 4000;

  function render(status, value) {
    const visible = status === "low" || status === "offline" || (always && status === "stable");
    card.hidden = !visible;
    if (!visible) return;
    card.dataset.state = status;
    title.textContent = labels[status];
    const measured = status !== "offline" && Number.isFinite(value) && value >= 0;
    card.classList.toggle("compact", compact && measured);
    reading.textContent = measured ? numberFormat.format(value) : "";
    bitrate.hidden = !measured;
    if (status === "stable" && !measured) card.hidden = true;
  }

  const preview = params.get("preview");
  if (Object.prototype.hasOwnProperty.call(previews, preview)) {
    const sample = previews[preview];
    render(sample.status, sample.bitrate_kbps);
    document.getElementById("preview-note").hidden = !card.hidden;
    return;
  }

  let shown = "unavailable";
  let pending = shown;
  let pendingSince = 0;

  function applySample({ status, bitrate_kbps: value }) {
    const now = performance.now();
    if (pending !== status) {
      pending = status;
      pendingSince = now;
    }
    // Debounce changes around the threshold, but replace a confirmed outage immediately.
    const holding = (status === "low" && shown !== "offline") || (status === "stable" && shown === "low");
    if (!holding || now - pendingSince >= settleMs) shown = status;
    if (shown !== status) {
      // The card retains its prior state while a sustained change is being confirmed.
      return;
    }
    render(shown, value);
  }

  async function poll() {
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 2500);
    try {
      const headers = { "X-Streamkit-Action": "overlay:status" };
      if (overlayToken) headers["X-Streamkit-Overlay-Token"] = overlayToken;
      const response = await fetch("/api/overlay/connection", {
        cache: "no-store",
        headers,
        signal: controller.signal,
      });
      if (!response.ok) throw new Error("Connection status is unavailable.");
      applySample(await response.json());
    } catch (error) {
      applySample({ status: "unavailable" });
    } finally {
      window.clearTimeout(timeout);
      window.setTimeout(poll, 1000);
    }
  }

  poll();
})();
