import React, { useState, useEffect } from "react";
import { useI18n, RichText } from "../i18n.jsx";

export default function DroneModal({ open, status, onClose, onProbe, onSave }) {
  const { t } = useI18n();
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
          <h3>{t("drone.title")}</h3>
          <button className="btn btn-ghost btn-xs" onClick={onClose}>✕</button>
        </div>
        <div className="modal-body">
          <div className="info-banner">
            <RichText text={t("drone.note")} />
          </div>

          <label className="field-label">{t("drone.mode")}</label>
          <select className="input" value={mode} onChange={(e) => setMode(e.target.value)}>
            <option value="demo">{t("drone.modeDemo")}</option>
            <option value="live">{t("drone.modeLive")}</option>
          </select>

          <label className="field-label">{t("drone.preset")}</label>
          <select className="input" value={preset} onChange={(e) => handlePresetChange(e.target.value)}>
            <option value="e88_wifi_uav">{t("drone.presetWifiUav")}</option>
            <option value="e88_legacy">{t("drone.presetLegacy")}</option>
            <option value="e88_custom">{t("drone.presetCustom")}</option>
          </select>

          <div className="grid-2">
            <div>
              <label className="field-label">{t("drone.ip")}</label>
              <input className="input" value={ip} onChange={(e) => setIp(e.target.value)} />
            </div>
            <div>
              <label className="field-label">{t("drone.udpPort")}</label>
              <input className="input" type="number" value={udpPort} onChange={(e) => setUdpPort(e.target.value)} />
            </div>
          </div>

          <label className="field-label">{t("drone.rtspUrl")}</label>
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
            {probing ? t("drone.probing") : t("drone.probe")}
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
            {t("drone.apply")}
          </button>
        </div>
      </div>
    </div>
  );
}
