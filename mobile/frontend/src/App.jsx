import React, { useEffect, useState, useCallback } from "react";
import FpvCockpit from "./components/FpvCockpit.jsx";
import LeafCropper from "./components/LeafCropper.jsx";
import AnalysisPanel from "./components/AnalysisPanel.jsx";
import DroneModal from "./components/DroneModal.jsx";
import TelegramModal from "./components/TelegramModal.jsx";

const DEFAULT_CROP = { x: 0.25, y: 0.2, width: 0.5, height: 0.55 };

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

export default function App() {
  const [activeView, setActiveView] = useState("fpv"); // "fpv" | "lab"
  const [status, setStatus] = useState({
    mode: "demo",
    connected: true,
    flying: false,
    battery_pct: 94,
    altitude_m: 0,
    signal_dbm: -48,
    packets_sent: 0,
    video_source: "Demo Paddy Field Feed",
    last_error: "",
    presets: {},
  });
  const [samples, setSamples] = useState([]);
  const [selectedSample, setSelectedSample] = useState("");
  const [crop, setCrop] = useState(DEFAULT_CROP);
  const [analysis, setAnalysis] = useState(null);
  const [analyzing, setAnalyzing] = useState(false);

  const [telegramCfg, setTelegramCfg] = useState({
    configured: false,
    auto_alert: false,
    min_confidence: 0.6,
    queued_count: 0,
  });
  const [fieldNote, setFieldNote] = useState("");
  const [sendingTelegram, setSendingTelegram] = useState(false);
  const [telegramStatus, setTelegramStatus] = useState({
    text: "Configure @BotFather token & chat ID in Telegram settings.",
    color: "",
  });

  const [droneModalOpen, setDroneModalOpen] = useState(false);
  const [telegramModalOpen, setTelegramModalOpen] = useState(false);

  const refreshTelegram = useCallback(async () => {
    try {
      const cfg = await api("/api/telegram/config");
      setTelegramCfg(cfg);
    } catch (_) {}
  }, []);

  useEffect(() => {
    api("/api/drone/samples")
      .then((d) => {
        setSamples(d.samples || []);
        if (d.samples?.length) setSelectedSample(d.samples[0].id);
      })
      .catch(() => {});
    refreshTelegram();

    const timer = setInterval(() => {
      api("/api/drone/status").then(setStatus).catch(() => {});
    }, 1000);
    return () => clearInterval(timer);
  }, [refreshTelegram]);

  const handleSelectSample = async (id) => {
    setSelectedSample(id);
    if (!id) return;
    const st = await api(`/api/drone/sample/${id}`, { method: "POST" });
    setStatus(st);
  };

  const handleUploadPhoto = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    const st = await api("/api/drone/upload-frame", { method: "POST", body: fd });
    setStatus(st);
    e.target.value = "";
  };

  const handleTelegramFeedback = (tg) => {
    if (tg.ok) {
      setTelegramStatus({ text: "Alert sent to Telegram!", color: "#34d399" });
    } else if (tg.status === "queued") {
      setTelegramStatus({
        text: "Offline (Drone Wi-Fi?): Alert queued locally.",
        color: "#fbbf24",
      });
    } else {
      setTelegramStatus({ text: tg.error || "Telegram alert failed.", color: "#f87171" });
    }
    refreshTelegram();
  };

  const handleAnalyze = async (silent = false) => {
    if (!silent) setAnalyzing(true);
    try {
      const res = await api("/api/analyze/current", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          crop,
          confidence_threshold: telegramCfg.min_confidence || 0.6,
          auto_alert: silent ? false : (telegramCfg.auto_alert || false),
          note: silent ? "" : fieldNote.trim(),
        }),
      });
      if (!silent) {
        setAnalysis(res);
        if (res.telegram) handleTelegramFeedback(res.telegram);
      }
      return res;
    } catch (err) {
      if (!silent) alert(`Analysis failed: ${err.message}`);
      return null;
    } finally {
      if (!silent) setAnalyzing(false);
    }
  };

  const handleSendTelegram = async () => {
    setSendingTelegram(true);
    try {
      const res = await api("/api/telegram/send-last", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ note: fieldNote.trim() }),
      });
      handleTelegramFeedback(res);
    } catch (err) {
      alert(err.message);
    } finally {
      setSendingTelegram(false);
    }
  };

  const handleFlushQueue = async () => {
    const res = await api("/api/telegram/flush", { method: "POST" });
    alert(`Sent ${res.sent} queued alert(s). Remaining: ${res.remaining}`);
    refreshTelegram();
  };

  const handleDroneCommand = async (action) => {
    const st = await api("/api/drone/command", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action }),
    });
    setStatus(st);
  };

  const handleStickChange = (sticks) => {
    api("/api/drone/control", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(sticks),
    }).catch(() => {});
  };

  const pillClass =
    status.mode === "demo" ? "demo" : status.connected ? "live" : "offline";
  const pillText =
    status.mode === "demo"
      ? status.flying
        ? "DEMO • FLYING"
        : "DEMO READY"
      : status.connected
      ? "LIVE FPV"
      : "E88 WAITING";

  return (
    <>
      {activeView === "fpv" ? (
        <FpvCockpit
          status={status}
          samples={samples}
          selectedSample={selectedSample}
          onSelectSample={handleSelectSample}
          crop={crop}
          onCropChange={setCrop}
          onResetCrop={() => setCrop(DEFAULT_CROP)}
          analyzing={analyzing}
          analysis={analysis}
          sendingTelegram={sendingTelegram}
          queuedCount={telegramCfg.queued_count || 0}
          onCommand={handleDroneCommand}
          onStickChange={handleStickChange}
          onAnalyze={() => handleAnalyze(false)}
          onScoutScan={() => handleAnalyze(true)}
          onSendTelegram={handleSendTelegram}
          onOpenDroneModal={() => setDroneModalOpen(true)}
          onOpenTelegramModal={() => setTelegramModalOpen(true)}
          onOpenLab={() => setActiveView("lab")}
        />
      ) : (
        <div className="lab-shell">
          <header className="topbar">
            <div className="brand">
              <div className="brand-logo">FE</div>
              <div>
                <div className="brand-title">FieldEcho</div>
                <div className="brand-sub">Rice Leaf AI • Leaf Lab</div>
              </div>
            </div>
            <div className="topbar-actions">
              <span className={`status-pill ${pillClass}`}>
                <span className="dot" />
                <span>{pillText}</span>
              </span>
              <button className="btn btn-fpv btn-sm" onClick={() => setActiveView("fpv")}>
                FPV Flight View
              </button>
              <button className="btn btn-ghost btn-sm" onClick={() => setDroneModalOpen(true)}>
                Drone Setup
              </button>
              <button className="btn btn-ghost btn-sm" onClick={() => setTelegramModalOpen(true)}>
                Telegram
                {telegramCfg.queued_count > 0 && (
                  <span className="badge">{telegramCfg.queued_count}</span>
                )}
              </button>
            </div>
          </header>

          <main className="dashboard">
            <section className="panel fpv-panel">
              <div className="panel-header">
                <div>
                  <h2>Leaf Frame &amp; Cropper</h2>
                  <p className="muted">{status.last_error || status.video_source}</p>
                </div>
                <button className="btn btn-ghost btn-xs" onClick={() => setCrop(DEFAULT_CROP)}>
                  Reset Crop
                </button>
              </div>

              <LeafCropper crop={crop} onChange={setCrop} />

              <div className="toolbar">
                <select
                  className="input input-sm"
                  value={selectedSample}
                  onChange={(e) => handleSelectSample(e.target.value)}
                >
                  <option value="">-- Select Demo Leaf Sample --</option>
                  {samples.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.label}
                    </option>
                  ))}
                </select>

                <label className="btn btn-secondary btn-sm file-btn">
                  Camera / Photo
                  <input type="file" accept="image/*" capture="environment" hidden onChange={handleUploadPhoto} />
                </label>

                <button className="btn btn-primary btn-sm" disabled={analyzing} onClick={() => handleAnalyze(false)}>
                  {analyzing ? "Analyzing..." : "Analyze Leaf Crop"}
                </button>
              </div>
            </section>

            <AnalysisPanel
              analysis={analysis}
              fieldNote={fieldNote}
              onFieldNoteChange={setFieldNote}
              onSendTelegram={handleSendTelegram}
              sendingTelegram={sendingTelegram}
              telegramStatus={telegramStatus}
              queuedCount={telegramCfg.queued_count || 0}
              onFlushQueue={handleFlushQueue}
            />
          </main>
        </div>
      )}

      <DroneModal
        open={droneModalOpen}
        status={status}
        onClose={() => setDroneModalOpen(false)}
        onProbe={(payload) =>
          api("/api/drone/probe", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
          })
        }
        onSave={async (payload) => {
          const st = await api("/api/drone/config", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
          });
          setStatus(st);
          setDroneModalOpen(false);
        }}
      />

      <TelegramModal
        open={telegramModalOpen}
        config={telegramCfg}
        onClose={() => setTelegramModalOpen(false)}
        onSave={async (payload, closeAfter) => {
          await api("/api/telegram/config", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
          });
          await refreshTelegram();
          if (closeAfter) setTelegramModalOpen(false);
        }}
        onTest={() => api("/api/telegram/test", { method: "POST" })}
      />
    </>
  );
}
