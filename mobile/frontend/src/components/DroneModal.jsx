import React, { useState, useEffect } from "react";

export default function DroneModal({ open, status, onClose, onProbe, onSave }) {
  const [mode, setMode] = useState(status.mode || "demo");
  const [preset, setPreset] = useState(status.preset || "e88_wifi_uav");
  const [ip, setIp] = useState(status.ip || "192.168.1.1");
  const [udpPort, setUdpPort] = useState(status.udp_port || 8800);
  const [rtspUrl, setRtspUrl] = useState(status.rtsp_url || "rtsp://192.168.1.1:7070/webcam");
  const [probeRes, setProbeRes] = useState(null);
  const [probing, setProbing] = useState(false);

  useEffect(() => {
    if (open) {
      setMode(status.mode || "demo");
      setPreset(status.preset || "e88_wifi_uav");
      setIp(status.ip || "192.168.1.1");
      setUdpPort(status.udp_port || 8800);
      setRtspUrl(status.rtsp_url || "rtsp://192.168.1.1:7070/webcam");
    }
  }, [open, status]);

  if (!open) return null;

  const handlePresetChange = (val) => {
    setPreset(val);
    const p = status.presets?.[val];
    if (p) {
      setIp(p.ip);
      setUdpPort(p.udp_port);
      setRtspUrl(p.rtsp_url);
    }
  };

  const handleProbe = async () => {
    setProbing(true);
    setProbeRes(null);
    try {
      const res = await onProbe({ ip: ip.trim(), udp_port: Number(udpPort) || 8800, rtsp_url: rtspUrl.trim() });
      setProbeRes(res);
    } catch (err) {
      setProbeRes({ rtsp_reachable: false, hint: err.message, rtsp_detail: "", udp_detail: "" });
    } finally {
      setProbing(false);
    }
  };

  return (
    <div className="modal">
      <div className="modal-card">
        <div className="modal-header">
          <h3>E88 Pro (B09H2626X4) Connection</h3>
          <button className="btn btn-ghost btn-xs" onClick={onClose}>✕</button>
        </div>
        <div className="modal-body">
          <div className="info-banner">
            <strong>Honest Setup Note:</strong> The E88 Pro has no official SDK. Connect your phone/Mac to its Wi-Fi hotspot (e.g. <code>FLOW-xxxxxx</code> or <code>WiFi_4K_xxxxxx</code>), then probe the connection below. Use <strong>Demo Mode</strong> anytime to present without flying.
          </div>

          <label className="field-label">Operating Mode</label>
          <select className="input" value={mode} onChange={(e) => setMode(e.target.value)}>
            <option value="demo">Demo Simulation Mode (Dataset / Camera)</option>
            <option value="live">Live E88 Pro Wi-Fi Mode (UDP + RTSP)</option>
          </select>

          <label className="field-label">Firmware Preset</label>
          <select className="input" value={preset} onChange={(e) => handlePresetChange(e.target.value)}>
            <option value="e88_wifi_uav">E88 Pro / WiFi UAV (192.168.1.1:8800)</option>
            <option value="e88_legacy">E88 / E58 Variant (192.168.0.1:8090)</option>
            <option value="e88_custom">Custom IP / Port</option>
          </select>

          <div className="grid-2">
            <div>
              <label className="field-label">Drone IP</label>
              <input className="input" value={ip} onChange={(e) => setIp(e.target.value)} />
            </div>
            <div>
              <label className="field-label">UDP Control Port</label>
              <input className="input" type="number" value={udpPort} onChange={(e) => setUdpPort(e.target.value)} />
            </div>
          </div>

          <label className="field-label">RTSP Video URL</label>
          <input className="input" value={rtspUrl} onChange={(e) => setRtspUrl(e.target.value)} />

          {probeRes && (
            <div className={`probe-result ${probeRes.rtsp_reachable ? "ok" : "err"}`}>
              <strong>{probeRes.hint}</strong>
              {probeRes.rtsp_detail && <div>{probeRes.rtsp_detail}</div>}
              {probeRes.udp_detail && <div>{probeRes.udp_detail}</div>}
            </div>
          )}
        </div>
        <div className="modal-footer">
          <button className="btn btn-secondary" onClick={handleProbe} disabled={probing}>
            {probing ? "Probing..." : "Probe Connection"}
          </button>
          <button
            className="btn btn-primary"
            onClick={() =>
              onSave({
                mode,
                preset,
                ip: ip.trim(),
                udp_port: Number(udpPort) || 8800,
                rtsp_url: rtspUrl.trim(),
              })
            }
          >
            Apply Settings
          </button>
        </div>
      </div>
    </div>
  );
}
