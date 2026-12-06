import React, { useState, useEffect } from "react";

export default function TelegramModal({ open, config, onClose, onSave, onTest }) {
  const [botToken, setBotToken] = useState("");
  const [chatId, setChatId] = useState(config.chat_id || "");
  const [threshold, setThreshold] = useState(config.min_confidence ?? 0.6);
  const [autoAlert, setAutoAlert] = useState(!!config.auto_alert);
  const [testResult, setTestResult] = useState(null);
  const [testing, setTesting] = useState(false);

  useEffect(() => {
    if (open) {
      setChatId(config.chat_id || "");
      setThreshold(config.min_confidence ?? 0.6);
      setAutoAlert(!!config.auto_alert);
      setTestResult(null);
    }
  }, [open, config]);

  if (!open) return null;

  const buildPayload = () => {
    const payload = {
      chat_id: chatId.trim(),
      min_confidence: parseFloat(threshold) || 0.6,
      auto_alert: autoAlert,
    };
    if (botToken.trim()) payload.bot_token = botToken.trim();
    return payload;
  };

  const handleTest = async () => {
    setTesting(true);
    setTestResult(null);
    try {
      await onSave(buildPayload(), false);
      const res = await onTest();
      setTestResult(res);
    } catch (err) {
      setTestResult({ ok: false, error: err.message });
    } finally {
      setTesting(false);
    }
  };

  return (
    <div className="modal">
      <div className="modal-card">
        <div className="modal-header">
          <h3>Telegram Bot Setup (@BotFather)</h3>
          <button className="btn btn-ghost btn-xs" onClick={onClose}>✕</button>
        </div>
        <div className="modal-body">
          <details className="setup-guide" open>
            <summary>How to create your Bot &amp; get Chat ID (3 steps)</summary>
            <ol>
              <li>Open Telegram, search <strong>@BotFather</strong>, send <code>/newbot</code>, name your bot (e.g. <em>FieldEcho Alert</em>), and copy the <strong>Bot Token</strong>.</li>
              <li>Search your new bot by username and tap <strong>Start</strong> (send any message like <code>hi</code>).</li>
              <li>Message <strong>@userinfobot</strong> on Telegram to get your numeric <strong>Chat ID</strong> (or use a group ID).</li>
            </ol>
          </details>

          <label className="field-label">Bot Token</label>
          <input
            type="password"
            className="input"
            value={botToken}
            onChange={(e) => setBotToken(e.target.value)}
            placeholder={
              config.has_token
                ? `Saved (${config.bot_token_masked})`
                : "123456789:ABCdefGHIjklMNO..."
            }
          />

          <div className="grid-2">
            <div>
              <label className="field-label">Chat ID</label>
              <input className="input" value={chatId} onChange={(e) => setChatId(e.target.value)} placeholder="e.g. 987654321" />
            </div>
            <div>
              <label className="field-label">Confidence Threshold</label>
              <input
                type="number"
                step="0.05"
                min="0.1"
                max="0.99"
                className="input"
                value={threshold}
                onChange={(e) => setThreshold(e.target.value)}
              />
            </div>
          </div>

          <label className="checkbox-row">
            <input type="checkbox" checked={autoAlert} onChange={(e) => setAutoAlert(e.target.checked)} />
            <span>Auto-send Telegram alert whenever a disease is detected above threshold</span>
          </label>

          {testResult && (
            <div className={`probe-result ${testResult.ok ? "ok" : "err"}`}>
              {testResult.ok
                ? `Connected! Test message sent from @${testResult.bot_username}.`
                : testResult.error}
            </div>
          )}
        </div>
        <div className="modal-footer">
          <button className="btn btn-secondary" onClick={handleTest} disabled={testing}>
            {testing ? "Testing..." : "Save & Test Bot"}
          </button>
          <button className="btn btn-primary" onClick={() => onSave(buildPayload(), true)}>
            Save
          </button>
        </div>
      </div>
    </div>
  );
}
