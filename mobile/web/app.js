(() => {
  const $ = (id) => document.getElementById(id);

  const state = {
    crop: { x: 0.25, y: 0.20, width: 0.50, height: 0.55 },
    sticks: { roll: 0, pitch: 0, throttle: 0, yaw: 0 },
    presets: {},
    telegram: { configured: false, auto_alert: false, min_confidence: 0.6, queued_count: 0 },
    hasAnalysis: false,
  };

  // ── Helpers ────────────────────────────────────────────────────────────────
  async function api(url, opts = {}) {
    const res = await fetch(url, opts);
    if (!res.ok) {
      let msg = `HTTP ${res.status}`;
      try {
        const err = await res.json();
        msg = err.detail || err.error || msg;
      } catch (_) {}
      throw new Error(msg);
    }
    return res.json();
  }

  function setCropBoxDOM() {
    const box = $("cropBox");
    box.style.left = `${state.crop.x * 100}%`;
    box.style.top = `${state.crop.y * 100}%`;
    box.style.width = `${state.crop.width * 100}%`;
    box.style.height = `${state.crop.height * 100}%`;
  }

  // ── Interactive Leaf Cropper (Mouse + Touch) ───────────────────────────────
  function initCropper() {
    const wrap = $("viewportWrap");
    const box = $("cropBox");
    const handle = $("cropHandle");
    let dragMode = null; // "move" | "resize"
    let startX = 0, startY = 0;
    let startCrop = null;

    const getPoint = (e) => {
      const t = e.touches ? e.touches[0] : e;
      return { x: t.clientX, y: t.clientY };
    };

    const onStart = (mode) => (e) => {
      e.preventDefault();
      e.stopPropagation();
      dragMode = mode;
      const pt = getPoint(e);
      startX = pt.x;
      startY = pt.y;
      startCrop = { ...state.crop };
    };

    const onMove = (e) => {
      if (!dragMode) return;
      e.preventDefault();
      const rect = wrap.getBoundingClientRect();
      const pt = getPoint(e);
      const dx = (pt.x - startX) / rect.width;
      const dy = (pt.y - startY) / rect.height;

      if (dragMode === "move") {
        state.crop.x = Math.max(0, Math.min(1 - startCrop.width, startCrop.x + dx));
        state.crop.y = Math.max(0, Math.min(1 - startCrop.height, startCrop.y + dy));
      } else if (dragMode === "resize") {
        state.crop.width = Math.max(0.10, Math.min(1 - startCrop.x, startCrop.width + dx));
        state.crop.height = Math.max(0.10, Math.min(1 - startCrop.y, startCrop.height + dy));
      }
      setCropBoxDOM();
    };

    const onEnd = () => { dragMode = null; };

    box.addEventListener("mousedown", onStart("move"));
    box.addEventListener("touchstart", onStart("move"), { passive: false });
    handle.addEventListener("mousedown", onStart("resize"));
    handle.addEventListener("touchstart", onStart("resize"), { passive: false });

    window.addEventListener("mousemove", onMove);
    window.addEventListener("touchmove", onMove, { passive: false });
    window.addEventListener("mouseup", onEnd);
    window.addEventListener("touchend", onEnd);

    $("resetCropBtn").addEventListener("click", () => {
      state.crop = { x: 0.25, y: 0.20, width: 0.50, height: 0.55 };
      setCropBoxDOM();
    });

    setCropBoxDOM();
  }

  // ── Dual Virtual Joysticks ─────────────────────────────────────────────────
  function initJoystick(padEl, onChange) {
    const knob = padEl.querySelector(".joystick-knob");
    let active = false;
    let pointerId = null;

    const updateStick = (clientX, clientY) => {
      const rect = padEl.getBoundingClientRect();
      const radius = rect.width / 2 - 20;
      const cx = rect.left + rect.width / 2;
      const cy = rect.top + rect.height / 2;

      let dx = clientX - cx;
      let dy = clientY - cy;
      const dist = Math.hypot(dx, dy);
      if (dist > radius) {
        dx = (dx / dist) * radius;
        dy = (dy / dist) * radius;
      }

      knob.style.left = `${50 + (dx / rect.width) * 100}%`;
      knob.style.top = `${50 + (dy / rect.height) * 100}%`;

      const nx = +(dx / radius).toFixed(2);
      const ny = +(-dy / radius).toFixed(2); // up is +1
      onChange(nx, ny);
    };

    const resetStick = () => {
      active = false;
      pointerId = null;
      knob.style.left = "50%";
      knob.style.top = "50%";
      onChange(0, 0);
    };

    padEl.addEventListener("pointerdown", (e) => {
      e.preventDefault();
      active = true;
      pointerId = e.pointerId;
      padEl.setPointerCapture(pointerId);
      updateStick(e.clientX, e.clientY);
    });
    padEl.addEventListener("pointermove", (e) => {
      if (!active || e.pointerId !== pointerId) return;
      updateStick(e.clientX, e.clientY);
    });
    padEl.addEventListener("pointerup", resetStick);
    padEl.addEventListener("pointercancel", resetStick);
  }

  function initController() {
    let lastSent = 0;
    const pushControls = (force = false) => {
      const now = Date.now();
      if (!force && now - lastSent < 70) return;
      lastSent = now;
      api("/api/drone/control", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(state.sticks),
      }).catch(() => {});
    };

    initJoystick($("stickLeft"), (yaw, throttle) => {
      state.sticks.yaw = yaw;
      state.sticks.throttle = throttle;
      $("leftReadout").textContent = `${throttle.toFixed(1)}, ${yaw.toFixed(1)}`;
      pushControls(yaw === 0 && throttle === 0);
    });

    initJoystick($("stickRight"), (roll, pitch) => {
      state.sticks.roll = roll;
      state.sticks.pitch = pitch;
      $("rightReadout").textContent = `${pitch.toFixed(1)}, ${roll.toFixed(1)}`;
      pushControls(roll === 0 && pitch === 0);
    });

    document.querySelectorAll("[data-cmd]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const action = btn.getAttribute("data-cmd");
        try {
          const st = await api("/api/drone/command", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ action }),
          });
          renderStatus(st);
        } catch (err) {
          alert(err.message);
        }
      });
    });
  }

  // ── Status & Demo Samples ──────────────────────────────────────────────────
  function renderStatus(st) {
    state.presets = st.presets || state.presets;
    $("hudAlt").textContent = `${st.altitude_m.toFixed(1)}m`;
    $("hudBat").textContent = `${Math.round(st.battery_pct)}%`;
    $("hudPkt").textContent = `${st.packets_sent}`;
    $("videoSourceLabel").textContent = st.last_error || st.video_source;

    const pill = $("statusPill");
    const txt = $("statusText");
    pill.classList.remove("demo", "live", "offline");
    if (st.mode === "demo") {
      pill.classList.add("demo");
      txt.textContent = st.flying ? "DEMO • FLYING" : "DEMO MODE";
    } else if (st.connected) {
      pill.classList.add("live");
      txt.textContent = "LIVE E88";
    } else {
      pill.classList.add("offline");
      txt.textContent = "E88 WAITING";
    }
  }

  async function loadDemoSamples() {
    try {
      const data = await api("/api/drone/samples");
      const sel = $("demoSampleSelect");
      sel.innerHTML = `<option value="">-- Select Demo Leaf Sample --</option>`;
      for (const s of data.samples) {
        const opt = document.createElement("option");
        opt.value = s.id;
        opt.textContent = s.label;
        sel.appendChild(opt);
      }
      if (data.samples.length > 0) sel.value = data.samples[0].id;
    } catch (_) {}
  }

  // ── Disease Analysis ───────────────────────────────────────────────────────
  function renderAnalysis(res) {
    state.hasAnalysis = true;
    $("croppedPreview").src = res.cropped_image_b64;
    $("croppedPreview").classList.remove("hidden");
    $("croppedPlaceholder").classList.add("hidden");

    $("inferenceTimeChip").textContent = `${res.inference_ms} ms`;
    $("inferenceTimeChip").classList.remove("hidden");

    const badge = $("diagBadge");
    badge.className = "severity-badge";
    const sev = (res.advisory?.severity || "neutral").toLowerCase();
    badge.classList.add(sev);
    badge.textContent = res.advisory?.severity || "Result";

    $("diagConfidence").textContent = `${(res.top_confidence * 100).toFixed(1)}%`;
    $("diagTitle").textContent = res.is_uncertain
      ? `Uncertain (Top: ${res.raw_top_label})`
      : res.top_label;
    $("diagSummary").textContent = res.advisory?.summary || "";
    $("diagAction").textContent = res.advisory?.action || "";

    const list = $("probsList");
    list.innerHTML = "";
    for (const item of res.probabilities) {
      const pct = (item.confidence * 100).toFixed(1);
      const row = document.createElement("div");
      row.className = "prob-row";
      row.innerHTML = `
        <span>${item.label}</span>
        <div class="bar-track"><div class="bar-fill" style="width:${pct}%"></div></div>
        <span>${pct}%</span>
      `;
      list.appendChild(row);
    }

    $("sendTelegramBtn").disabled = false;

    if (res.telegram) {
      handleTelegramFeedback(res.telegram);
    }
  }

  function handleTelegramFeedback(tg) {
    const msg = $("telegramStatusMsg");
    if (tg.ok) {
      msg.textContent = "Alert sent to Telegram!";
      msg.style.color = "#34d399";
    } else if (tg.status === "queued") {
      msg.textContent = "Offline (Drone Wi-Fi?): Alert queued locally.";
      msg.style.color = "#fbbf24";
    } else {
      msg.textContent = tg.error || "Telegram alert failed.";
      msg.style.color = "#f87171";
    }
    refreshTelegramConfig();
  }

  async function runAnalyzeCurrent() {
    const btn = $("analyzeBtn");
    btn.disabled = true;
    btn.textContent = "Analyzing...";
    try {
      const res = await api("/api/analyze/current", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          crop: state.crop,
          confidence_threshold: state.telegram.min_confidence || 0.60,
          auto_alert: state.telegram.auto_alert || false,
          note: $("fieldNoteInput").value.trim(),
        }),
      });
      renderAnalysis(res);
    } catch (err) {
      alert(`Analysis failed: ${err.message}`);
    } finally {
      btn.disabled = false;
      btn.textContent = "Analyze Crop";
    }
  }

  // ── Telegram Config & Modals ───────────────────────────────────────────────
  async function refreshTelegramConfig() {
    try {
      const cfg = await api("/api/telegram/config");
      state.telegram = cfg;
      $("tgChatInput").value = cfg.chat_id || "";
      $("tgThresholdInput").value = cfg.min_confidence ?? 0.60;
      $("tgAutoAlertInput").checked = !!cfg.auto_alert;
      if (cfg.has_token && !$("tgTokenInput").value) {
        $("tgTokenInput").placeholder = `Saved (${cfg.bot_token_masked})`;
      }
      const badge = $("queueBadge");
      const flushBtn = $("flushQueueBtn");
      if (cfg.queued_count > 0) {
        badge.textContent = cfg.queued_count;
        badge.classList.remove("hidden");
        flushBtn.classList.remove("hidden");
      } else {
        badge.classList.add("hidden");
        flushBtn.classList.add("hidden");
      }
    } catch (_) {}
  }

  function initModals() {
    $("openDroneModalBtn").addEventListener("click", () => $("droneModal").classList.remove("hidden"));
    $("openTelegramModalBtn").addEventListener("click", () => $("telegramModal").classList.remove("hidden"));
    document.querySelectorAll(".close-modal").forEach((btn) => {
      btn.addEventListener("click", () => $(btn.getAttribute("data-close")).classList.add("hidden"));
    });

    $("dronePresetSelect").addEventListener("change", (e) => {
      const p = state.presets[e.target.value];
      if (!p) return;
      $("droneIpInput").value = p.ip;
      $("dronePortInput").value = p.udp_port;
      $("droneRtspInput").value = p.rtsp_url;
    });

    $("probeDroneBtn").addEventListener("click", async () => {
      const box = $("probeResultBox");
      box.className = "probe-result";
      box.textContent = "Probing drone Wi-Fi IP & ports...";
      box.classList.remove("hidden");
      try {
        const res = await api("/api/drone/probe", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            ip: $("droneIpInput").value.trim(),
            udp_port: parseInt($("dronePortInput").value, 10) || 8800,
            rtsp_url: $("droneRtspInput").value.trim(),
          }),
        });
        box.classList.add(res.rtsp_reachable ? "ok" : "err");
        box.innerHTML = `<strong>${res.hint}</strong><br/>${res.rtsp_detail}<br/>${res.udp_detail}`;
      } catch (err) {
        box.classList.add("err");
        box.textContent = err.message;
      }
    });

    $("saveDroneBtn").addEventListener("click", async () => {
      try {
        const st = await api("/api/drone/config", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            mode: $("droneModeSelect").value,
            preset: $("dronePresetSelect").value,
            ip: $("droneIpInput").value.trim(),
            udp_port: parseInt($("dronePortInput").value, 10) || 8800,
            rtsp_url: $("droneRtspInput").value.trim(),
          }),
        });
        renderStatus(st);
        $("droneModal").classList.add("hidden");
      } catch (err) {
        alert(err.message);
      }
    });

    const saveTgPayload = async () => {
      const payload = {
        chat_id: $("tgChatInput").value.trim(),
        min_confidence: parseFloat($("tgThresholdInput").value) || 0.60,
        auto_alert: $("tgAutoAlertInput").checked,
      };
      const tok = $("tgTokenInput").value.trim();
      if (tok) payload.bot_token = tok;
      return api("/api/telegram/config", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
    };

    $("saveTelegramBtn").addEventListener("click", async () => {
      await saveTgPayload();
      await refreshTelegramConfig();
      $("telegramModal").classList.add("hidden");
    });

    $("testTelegramBtn").addEventListener("click", async () => {
      const box = $("tgTestResultBox");
      box.className = "probe-result";
      box.textContent = "Testing Telegram bot...";
      box.classList.remove("hidden");
      try {
        await saveTgPayload();
        const res = await api("/api/telegram/test", { method: "POST" });
        if (res.ok) {
          box.classList.add("ok");
          box.textContent = `Connected! Test message sent from @${res.bot_username}.`;
        } else {
          box.classList.add("err");
          box.textContent = res.error;
        }
        await refreshTelegramConfig();
      } catch (err) {
        box.classList.add("err");
        box.textContent = err.message;
      }
    });
  }

  // ── Init ───────────────────────────────────────────────────────────────────
  initCropper();
  initController();
  initModals();
  loadDemoSamples();
  refreshTelegramConfig();

  $("demoSampleSelect").addEventListener("change", async (e) => {
    if (!e.target.value) return;
    const st = await api(`/api/drone/sample/${e.target.value}`, { method: "POST" });
    renderStatus(st);
  });

  $("photoUploadInput").addEventListener("change", async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    const st = await api("/api/drone/upload-frame", { method: "POST", body: fd });
    renderStatus(st);
    e.target.value = "";
  });

  $("analyzeBtn").addEventListener("click", runAnalyzeCurrent);

  $("sendTelegramBtn").addEventListener("click", async () => {
    const btn = $("sendTelegramBtn");
    btn.disabled = true;
    try {
      const res = await api("/api/telegram/send-last", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ note: $("fieldNoteInput").value.trim() }),
      });
      handleTelegramFeedback(res);
    } catch (err) {
      alert(err.message);
    } finally {
      btn.disabled = !state.hasAnalysis;
    }
  });

  $("flushQueueBtn").addEventListener("click", async () => {
    const res = await api("/api/telegram/flush", { method: "POST" });
    alert(`Sent ${res.sent} queued alert(s). Remaining: ${res.remaining}`);
    refreshTelegramConfig();
  });

  setInterval(() => {
    api("/api/drone/status").then(renderStatus).catch(() => {});
  }, 1000);
})();
