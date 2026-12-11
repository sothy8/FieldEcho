import React, { useState, useEffect } from "react";
import { useI18n, RichText } from "../i18n.jsx";

export default function DroneModal({
  open,
  status,
  onClose,
  onProbe,
  onBleScan,
  onBleInspect,
  onSave,
}) {
  const { t } = useI18n();
  const [mode, setMode] = useState(status.mode || "demo");
  const [preset, setPreset] = useState(status.preset || "e88_wifi_uav");
  const [ip, setIp] = useState(status.ip || "192.168.1.1");
  const [udpPort, setUdpPort] = useState(status.udp_port || 8800);
  const [rtspUrl, setRtspUrl] = useState(status.rtsp_url || "rtsp://192.168.1.1:7070/webcam");

  const [bleAddress, setBleAddress] = useState(status.ble_address || "");
  const [bleName, setBleName] = useState(status.ble_name || "");
  const [bleWriteUuid, setBleWriteUuid] = useState(status.ble_write_uuid || "");
  const [bleNotifyUuid, setBleNotifyUuid] = useState(status.ble_notify_uuid || "");

  const [bleDevices, setBleDevices] = useState([]);
  const [scanningBle, setScanningBle] = useState(false);
  const [inspectingBle, setInspectingBle] = useState(false);
  const [bleServices, setBleServices] = useState([]);
  const [bleError, setBleError] = useState("");

  const [probeRes, setProbeRes] = useState(null);
  const [probing, setProbing] = useState(false);

  useEffect(() => {
    if (open) {
      setMode(status.mode || "demo");
      setPreset(status.preset || "e88_wifi_uav");
      setIp(status.ip || "192.168.1.1");
      setUdpPort(status.udp_port || 8800);
      setRtspUrl(status.rtsp_url || "rtsp://192.168.1.1:7070/webcam");
      setBleAddress(status.ble_address || "");
      setBleName(status.ble_name || "");
      setBleWriteUuid(status.ble_write_uuid || "");
      setBleNotifyUuid(status.ble_notify_uuid || "");
      setBleError("");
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
      const res = await onProbe({
        ip: ip.trim(),
        udp_port: Number(udpPort) || 8800,
        rtsp_url: rtspUrl.trim(),
      });
      setProbeRes(res);
    } catch (err) {
      setProbeRes({ rtsp_reachable: false, hint: err.message, rtsp_detail: "", udp_detail: "" });
    } finally {
      setProbing(false);
    }
  };

  const handleBleScan = async () => {
    setScanningBle(true);
    setBleError("");
    setBleServices([]);
    try {
      const res = await onBleScan();
      setBleDevices(res.devices || []);
      if (!res.devices?.length) {
        setBleError("No BLE devices found nearby. Make sure the drone is powered on and Bluetooth is enabled.");
      }
    } catch (err) {
      setBleError(err.message);
    } finally {
      setScanningBle(false);
    }
  };

  const handleBleInspect = async () => {
    if (!bleAddress.trim()) {
      setBleError("Select or enter a BLE device address first.");
      return;
    }
    setInspectingBle(true);
    setBleError("");
    try {
      const res = await onBleInspect(bleAddress.trim());
      setBleServices(res.services || []);
    } catch (err) {
      setBleError(err.message);
    } finally {
      setInspectingBle(false);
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
            <option value="ble">BLE Drone (Bluetooth Low Energy)</option>
            <option value="live">{t("drone.modeLive")}</option>
          </select>

          {mode === "ble" ? (
            <>
              <div className="ble-toolbar">
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={handleBleScan}
                  disabled={scanningBle}
                >
                  {scanningBle ? "Scanning BLE (5s)..." : "Scan BLE Devices"}
                </button>
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  onClick={handleBleInspect}
                  disabled={inspectingBle || !bleAddress.trim()}
                >
                  {inspectingBle ? "Inspecting..." : "Inspect GATT UUIDs"}
                </button>
              </div>

              {bleDevices.length > 0 && (
                <div className="ble-list">
                  {bleDevices.map((d) => (
                    <button
                      type="button"
                      key={d.address}
                      className={`ble-item ${bleAddress === d.address ? "selected" : ""}`}
                      onClick={() => {
                        setBleAddress(d.address);
                        setBleName(d.name);
                        setBleServices([]);
                      }}
                    >
                      <div>
                        <strong>{d.name}</strong>
                        <div className="muted">{d.address}</div>
                      </div>
                      <span className="chip">{d.rssi ?? "?"} dBm</span>
                    </button>
                  ))}
                </div>
              )}

              {bleServices.length > 0 && (
                <div className="ble-list">
                  <div className="field-label">Tap a characteristic to assign Write / Notify UUID:</div>
                  {bleServices.map((svc) =>
                    svc.characteristics.map((ch) => {
                      const canWrite = ch.properties.some((p) => p.includes("write"));
                      const canNotify = ch.properties.some((p) => p.includes("notify") || p.includes("indicate"));
                      if (!canWrite && !canNotify) return null;
                      return (
                        <div key={`${svc.uuid}-${ch.uuid}`} className="ble-char-row">
                          <div className="ble-char-info">
                            <code>{ch.uuid}</code>
                            <span className="muted">{ch.properties.join(", ")}</span>
                          </div>
                          <div className="ble-char-actions">
                            {canWrite && (
                              <button
                                type="button"
                                className="btn btn-primary btn-xs"
                                onClick={() => setBleWriteUuid(ch.uuid)}
                              >
                                Use Write
                              </button>
                            )}
                            {canNotify && (
                              <button
                                type="button"
                                className="btn btn-ghost btn-xs"
                                onClick={() => setBleNotifyUuid(ch.uuid)}
                              >
                                Use Notify
                              </button>
                            )}
                          </div>
                        </div>
                      );
                    })
                  )}
                </div>
              )}

              <div className="grid-2">
                <div>
                  <label className="field-label">BLE Device Address / UUID</label>
                  <input
                    className="input"
                    placeholder="e.g. AA:BB:CC:DD:EE:FF or CoreBluetooth UUID"
                    value={bleAddress}
                    onChange={(e) => setBleAddress(e.target.value)}
                  />
                </div>
                <div>
                  <label className="field-label">Device Name (optional)</label>
                  <input
                    className="input"
                    placeholder="e.g. E88-BLE"
                    value={bleName}
                    onChange={(e) => setBleName(e.target.value)}
                  />
                </div>
              </div>

              <label className="field-label">BLE Write Characteristic UUID (Flight Control)</label>
              <input
                className="input"
                placeholder="e.g. 0000ffe1-0000-1000-8000-00805f9b34fb"
                value={bleWriteUuid}
                onChange={(e) => setBleWriteUuid(e.target.value)}
              />

              <label className="field-label">BLE Notify Characteristic UUID (Optional Telemetry)</label>
              <input
                className="input"
                placeholder="Optional notify UUID"
                value={bleNotifyUuid}
                onChange={(e) => setBleNotifyUuid(e.target.value)}
              />

              {bleError && <div className="probe-result err">{bleError}</div>}
            </>
          ) : (
            <>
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
            </>
          )}
        </div>
        <div className="modal-footer">
          {mode !== "ble" && (
            <button className="btn btn-secondary" onClick={handleProbe} disabled={probing}>
              {probing ? t("drone.probing") : t("drone.probe")}
            </button>
          )}
          <button
            className="btn btn-primary"
            onClick={() =>
              onSave({
                mode,
                preset,
                ip: ip.trim(),
                udp_port: Number(udpPort) || 8800,
                rtsp_url: rtspUrl.trim(),
                ble_address: bleAddress.trim(),
                ble_name: bleName.trim(),
                ble_write_uuid: bleWriteUuid.trim(),
                ble_notify_uuid: bleNotifyUuid.trim(),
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
