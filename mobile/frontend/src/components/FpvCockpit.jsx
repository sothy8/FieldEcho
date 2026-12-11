import React, { useEffect, useRef, useState } from "react";
import { useI18n, LangToggle } from "../i18n.jsx";

function HudJoystick({ title, xLabel, yLabel, onChange }) {
  const padRef = useRef(null);
  const pointerIdRef = useRef(null);
  const [knob, setKnob] = useState({ xPct: 50, yPct: 50, active: false });
  const [axes, setAxes] = useState({ x: 0, y: 0 });

  const updateFromPointer = (clientX, clientY) => {
    const rect = padRef.current.getBoundingClientRect();
    const radius = rect.width / 2 - 22;
    const cx = rect.left + rect.width / 2;
    const cy = rect.top + rect.height / 2;

    let dx = clientX - cx;
    let dy = clientY - cy;
    const dist = Math.hypot(dx, dy);
    if (dist > radius) {
      dx = (dx / dist) * radius;
      dy = (dy / dist) * radius;
    }

    const nx = +(dx / radius).toFixed(2);
    const ny = +(-dy / radius).toFixed(2);

    setKnob({
      xPct: 50 + (dx / rect.width) * 100,
      yPct: 50 + (dy / rect.height) * 100,
      active: true,
    });
    setAxes({ x: nx, y: ny });
    onChange(nx, ny);
  };

  const resetStick = () => {
    pointerIdRef.current = null;
    setKnob({ xPct: 50, yPct: 50, active: false });
    setAxes({ x: 0, y: 0 });
    onChange(0, 0);
  };

  return (
    <div className="hud-stick-wrap">
      <div
        ref={padRef}
        className={`hud-stick-pad ${knob.active ? "active" : ""}`}
        onPointerDown={(e) => {
          e.preventDefault();
          pointerIdRef.current = e.pointerId;
          padRef.current.setPointerCapture(e.pointerId);
          updateFromPointer(e.clientX, e.clientY);
        }}
        onPointerMove={(e) => {
          if (pointerIdRef.current !== e.pointerId) return;
          updateFromPointer(e.clientX, e.clientY);
        }}
        onPointerUp={resetStick}
        onPointerCancel={resetStick}
      >
        <div className="hud-stick-ring" />
        <div className="hud-stick-cross" />
        <span className="hud-axis-tag top">{yLabel}+</span>
        <span className="hud-axis-tag bottom">{yLabel}-</span>
        <span className="hud-axis-tag left">{xLabel}-</span>
        <span className="hud-axis-tag right">{xLabel}+</span>
        <div
          className="hud-stick-knob"
          style={{ left: `${knob.xPct}%`, top: `${knob.yPct}%` }}
        />
      </div>
      <div className="hud-stick-readout">
        <span>{title}</span>
        <strong>
          {axes.y.toFixed(1)} / {axes.x.toFixed(1)}
        </strong>
      </div>
    </div>
  );
}

export default function FpvCockpit({
  status,
  samples,
  selectedSample,
  onSelectSample,
  crop,
  onCropChange,
  onResetCrop,
  analyzing,
  analysis,
  sendingTelegram,
  queuedCount,
  onCommand,
  onStickChange,
  onAnalyze,
  onScoutScan,
  onSendTelegram,
  onOpenDroneModal,
  onOpenTelegramModal,
  onOpenLab,
  onOpenChat,
}) {
  const { lang, t } = useI18n();
  const stageRef = useRef(null);
  const dragRef = useRef({ mode: null, startX: 0, startY: 0, startCrop: null });
  const sticksRef = useRef({ roll: 0, pitch: 0, throttle: 0, yaw: 0 });
  const lastSentRef = useRef(0);
  const scoutBusyRef = useRef(false);

  const [attitude, setAttitude] = useState({ roll: 0, pitch: 0 });
  const [fitMode, setFitMode] = useState("cover");
  const [showResultToast, setShowResultToast] = useState(false);
  const [autoScout, setAutoScout] = useState(false);
  const [scoutAlert, setScoutAlert] = useState(null);

  useEffect(() => {
    if (analysis) setShowResultToast(true);
  }, [analysis]);

  // Auto-Scout background scan loop
  useEffect(() => {
    if (!autoScout) {
      setScoutAlert(null);
      return;
    }
    let cancelled = false;
    const runScout = async () => {
      if (cancelled || scoutBusyRef.current || analyzing) return;
      scoutBusyRef.current = true;
      try {
        const res = await onScoutScan();
        if (!cancelled && res && !res.is_uncertain && res.top_label !== "normal") {
          setScoutAlert({
            label: res.top_label,
            label_kh: res.advisory_kh?.name || "",
            confidence: res.top_confidence,
            severity: res.advisory?.severity || "Alert",
          });
        } else if (!cancelled) {
          setScoutAlert(null);
        }
      } finally {
        scoutBusyRef.current = false;
      }
    };

    runScout();
    const id = setInterval(runScout, 1500);
    return () => {
      cancelled = true;
      clearInterval(id);
    };
  }, [autoScout, analyzing, onScoutScan]);

  // Target Box drag/resize handlers
  const startTargetDrag = (mode) => (e) => {
    e.preventDefault();
    e.stopPropagation();
    const pt = e.touches ? e.touches[0] : e;
    dragRef.current = {
      mode,
      startX: pt.clientX,
      startY: pt.clientY,
      startCrop: { ...crop },
    };
  };

  useEffect(() => {
    const onMove = (e) => {
      const { mode, startX, startY, startCrop } = dragRef.current;
      if (!mode || !stageRef.current) return;
      e.preventDefault();
      const rect = stageRef.current.getBoundingClientRect();
      const pt = e.touches ? e.touches[0] : e;
      const dx = (pt.x - startX) / rect.width;
      const dy = (pt.y - startY) / rect.height;

      if (mode === "move") {
        onCropChange({
          ...startCrop,
          x: Math.max(0, Math.min(1 - startCrop.width, startCrop.x + dx)),
          y: Math.max(0, Math.min(1 - startCrop.height, startCrop.y + dy)),
        });
      } else if (mode === "resize") {
        onCropChange({
          ...startCrop,
          width: Math.max(0.14, Math.min(1 - startCrop.x, startCrop.width + dx)),
          height: Math.max(0.14, Math.min(1 - startCrop.y, startCrop.height + dy)),
        });
      }
    };

    const onEnd = () => {
      dragRef.current.mode = null;
    };

    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onEnd);
    window.addEventListener("pointercancel", onEnd);
    return () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onEnd);
      window.removeEventListener("pointercancel", onEnd);
    };
  }, [onCropChange]);

  const handleStageTap = (e) => {
    if (e.target !== stageRef.current || !stageRef.current) return;
    const rect = stageRef.current.getBoundingClientRect();
    const nx = (e.clientX - rect.left) / rect.width;
    const ny = (e.clientY - rect.top) / rect.height;
    onCropChange({
      ...crop,
      x: Math.max(0, Math.min(1 - crop.width, nx - crop.width / 2)),
      y: Math.max(0, Math.min(1 - crop.height, ny - crop.height / 2)),
    });
  };

  const pushControls = (force = false) => {
    const now = Date.now();
    if (!force && now - lastSentRef.current < 65) return;
    lastSentRef.current = now;
    setAttitude({
      roll: sticksRef.current.roll,
      pitch: sticksRef.current.pitch,
    });
    onStickChange({ ...sticksRef.current });
  };

  useEffect(() => {
    const pressed = new Set();
    const syncKeys = () => {
      const throttle = (pressed.has("KeyW") ? 0.75 : 0) + (pressed.has("KeyS") ? -0.75 : 0);
      const yaw = (pressed.has("KeyD") ? 0.75 : 0) + (pressed.has("KeyA") ? -0.75 : 0);
      const pitch = (pressed.has("ArrowUp") ? 0.75 : 0) + (pressed.has("ArrowDown") ? -0.75 : 0);
      const roll = (pressed.has("ArrowRight") ? 0.75 : 0) + (pressed.has("ArrowLeft") ? -0.75 : 0);
      sticksRef.current = { roll, pitch, throttle, yaw };
      pushControls(true);
    };

    const onKeyDown = (e) => {
      if (["KeyW", "KeyA", "KeyS", "KeyD", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"].includes(e.code)) {
        if (["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement?.tagName)) return;
        e.preventDefault();
        if (!pressed.has(e.code)) {
          pressed.add(e.code);
          syncKeys();
        }
      }
    };
    const onKeyUp = (e) => {
      if (pressed.has(e.code)) {
        pressed.delete(e.code);
        syncKeys();
      }
    };

    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("keyup", onKeyUp);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("keyup", onKeyUp);
    };
  }, []);

  const pillClass =
    status.mode === "demo" ? "demo" : status.connected ? "live" : "offline";
  const pillText =
    status.mode === "demo"
      ? status.flying
        ? t("pill.demoFlying")
        : t("pill.demoReady")
      : status.mode === "ble"
      ? status.connected
        ? "BLE • READY"
        : "BLE • WAITING"
      : status.connected
      ? t("pill.live")
      : t("pill.waiting");
  const scoutLabel = scoutAlert
    ? lang === "km" && scoutAlert.label_kh
      ? scoutAlert.label_kh
      : scoutAlert.label
    : "";
  const resultLabel =
    analysis && lang === "km" && analysis.advisory_kh?.name ? analysis.advisory_kh.name : analysis?.top_label;
  const resultSummary =
    (lang === "km" ? analysis?.advisory_kh?.summary : null) || analysis?.advisory?.summary;

  return (
    <div className="fpv-cockpit">
      {/* Fullscreen Live Video Background */}
      <img
        src="/api/drone/stream"
        alt={t("fpv.streamAlt")}
        className={`fpv-bg-stream ${fitMode}`}
        draggable={false}
      />
      <div className="fpv-vignette" />

      {/* Interactive Target Stage (Tap to center, drag to move/resize) */}
      <div
        ref={stageRef}
        className="fpv-target-stage"
        onPointerDown={handleStageTap}
      >
        <div
          className={`fpv-target-box ${scoutAlert ? "spotted" : ""}`}
          style={{
            left: `${crop.x * 100}%`,
            top: `${crop.y * 100}%`,
            width: `${crop.width * 100}%`,
            height: `${crop.height * 100}%`,
          }}
          onPointerDown={startTargetDrag("move")}
        >
          <span className="fpv-target-tag">
            {scoutAlert
              ? `${scoutLabel} • ${(scoutAlert.confidence * 100).toFixed(0)}%`
              : t("fpv.captureZone")}
          </span>
          <div
            className="fpv-target-handle"
            onPointerDown={startTargetDrag("resize")}
            title={t("fpv.resizeTitle")}
          />
        </div>
      </div>

      {/* Center Artificial Horizon */}
      <div className="fpv-reticle" aria-hidden="true">
        <div
          className="fpv-horizon-line"
          style={{
            transform: `translateY(${attitude.pitch * -18}px) rotate(${attitude.roll * 16}deg)`,
          }}
        >
          <span className="horizon-wing left" />
          <span className="horizon-center-dot" />
          <span className="horizon-wing right" />
        </div>
      </div>

      {/* Top Glassmorphic Telemetry HUD */}
      <header className="fpv-hud-top">
        <div className="fpv-hud-left">
          <div className="hud-brand">
            <span className="hud-brand-badge">FE</span>
            <span className="hud-brand-name hide-xs">FieldEcho</span>
          </div>
          <span className={`status-pill ${pillClass}`}>
            <span className="dot" />
            <span>{pillText}</span>
          </span>
          {status.mode === "demo" && samples.length > 0 && (
            <select
              className="hud-sample-select hide-sm"
              value={selectedSample}
              onChange={(e) => onSelectSample(e.target.value)}
              aria-label={t("fpv.sampleAria")}
            >
              {samples.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.label}
                </option>
              ))}
            </select>
          )}
        </div>

        <div className="fpv-telemetry-bar">
          <div className="tele-item">
            <span className="tele-label">ALT</span>
            <strong>{status.altitude_m.toFixed(1)}m</strong>
          </div>
          <div className="tele-item">
            <span className="tele-label">BAT</span>
            <strong>{Math.round(status.battery_pct)}%</strong>
          </div>
          <div className="tele-item">
            <span className="tele-label">SIG</span>
            <strong>{status.signal_dbm ?? -48}dBm</strong>
          </div>
          <div className="tele-item hide-xs">
            <span className="tele-label">PKT</span>
            <strong>{status.packets_sent}</strong>
          </div>
        </div>

        <div className="fpv-hud-right">
          <button
            className={`hud-pill-btn ${autoScout ? "scout-on" : ""}`}
            onClick={() => setAutoScout((v) => !v)}
            title={t("fpv.scoutTitle")}
          >
            {autoScout ? t("fpv.scoutOn") : t("fpv.scoutOff")}
          </button>
          <button
            className="hud-pill-btn hide-sm"
            onClick={onResetCrop}
            title={t("fpv.centerTitle")}
          >
            {t("fpv.centerBox")}
          </button>
          <button
            className="hud-pill-btn"
            onClick={() => setFitMode((m) => (m === "cover" ? "contain" : "cover"))}
            title={t("fpv.fitTitle")}
          >
            {fitMode === "cover" ? t("fpv.fit") : t("fpv.fill")}
          </button>
          <button className="hud-pill-btn ai" onClick={onOpenChat}>
            {t("fpv.aiChat")}
          </button>
          <button className="hud-pill-btn accent" onClick={onOpenLab}>
            {t("fpv.leafLab")}
          </button>
          <button className="hud-pill-btn" onClick={onOpenDroneModal}>
            {t("fpv.setup")}
          </button>
          <button className="hud-pill-btn" onClick={onOpenTelegramModal}>
            {t("fpv.telegram")}
            {queuedCount > 0 && <span className="badge">{queuedCount}</span>}
          </button>
          <LangToggle className="hud-pill-btn" />
        </div>
      </header>

      {/* Auto-Scout Live Alert Pill */}
      {autoScout && scoutAlert && !showResultToast && (
        <div className="fpv-scout-banner">
          <span>
            {t("fpv.detected")} <strong>{scoutLabel}</strong> (
            {(scoutAlert.confidence * 100).toFixed(0)}%) {t("fpv.inZone")}
          </span>
          <button className="btn btn-primary btn-xs" onClick={onAnalyze}>
            {t("fpv.lockScan")}
          </button>
        </div>
      )}

      {/* Floating Analysis Toast */}
      {showResultToast && analysis && (
        <div className="fpv-result-toast">
          <div className="fpv-result-main">
            <div>
              <div className="fpv-result-label">
                {analysis.is_uncertain ? t("fpv.uncertainLeaf") : resultLabel}
                <span className="fpv-result-conf">
                  {(analysis.top_confidence * 100).toFixed(1)}%
                </span>
              </div>
              <div className="fpv-result-sub">
                {resultSummary || t("fpv.scanComplete")}
              </div>
            </div>
            <div className="fpv-result-actions">
              <button className="hud-pill-btn ai" onClick={onOpenChat}>
                {t("fpv.askAi")}
              </button>
              <button className="hud-pill-btn" onClick={onOpenLab}>
                {t("fpv.details")}
              </button>
              <button
                className="btn btn-primary btn-xs"
                disabled={sendingTelegram}
                onClick={onSendTelegram}
              >
                {sendingTelegram ? t("fpv.sending") : t("fpv.alert")}
              </button>
              <button
                className="hud-close-btn"
                onClick={() => setShowResultToast(false)}
                aria-label={t("fpv.dismiss")}
              >
                ✕
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Bottom Controls: Left Stick + Center Flight Dock + Right Stick */}
      <div className="fpv-hud-bottom">
        <HudJoystick
          title="THR / YAW"
          yLabel="T"
          xLabel="Y"
          onChange={(yaw, throttle) => {
            sticksRef.current.yaw = yaw;
            sticksRef.current.throttle = throttle;
            pushControls(yaw === 0 && throttle === 0);
          }}
        />

        <div className="fpv-flight-dock">
          <div className="fpv-dock-row">
            <button onClick={() => onCommand("takeoff")} className="hud-cmd-btn takeoff">
              {t("fpv.takeoff")}
            </button>
            <button onClick={() => onCommand("land")} className="hud-cmd-btn land">
              {t("fpv.land")}
            </button>
            <button onClick={() => onCommand("calibrate")} className="hud-cmd-btn">
              {t("fpv.calibrate")}
            </button>
            <button onClick={() => onCommand("emergency_stop")} className="hud-cmd-btn stop">
              {t("fpv.stop")}
            </button>
          </div>
          <button
            className="hud-scan-btn"
            disabled={analyzing}
            onClick={onAnalyze}
          >
            {analyzing ? t("fpv.scanning") : t("fpv.captureScan")}
          </button>
        </div>

        <HudJoystick
          title="PITCH / ROLL"
          yLabel="P"
          xLabel="R"
          onChange={(roll, pitch) => {
            sticksRef.current.roll = roll;
            sticksRef.current.pitch = pitch;
            pushControls(roll === 0 && pitch === 0);
          }}
        />
      </div>
    </div>
  );
}
