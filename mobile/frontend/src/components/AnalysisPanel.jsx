import React from "react";

const DEFAULT_PROBS = [
  { label: "Bacterialblight", confidence: 0 },
  { label: "Blast", confidence: 0 },
  { label: "Brownspot", confidence: 0 },
  { label: "Tungro", confidence: 0 },
];

export default function AnalysisPanel({
  analysis,
  fieldNote,
  onFieldNoteChange,
  onSendTelegram,
  sendingTelegram,
  telegramStatus,
  queuedCount,
  onFlushQueue,
}) {
  const probs = analysis?.probabilities || DEFAULT_PROBS;
  const severity = (analysis?.advisory?.severity || "neutral").toLowerCase();

  return (
    <section className="panel analysis-panel">
      <div className="panel-header">
        <div>
          <h2>Disease Analysis &amp; Alerts</h2>
          <p className="muted">EfficientNet-B0 TFLite (FP16)</p>
        </div>
        {analysis && <span className="chip">{analysis.inference_ms} ms</span>}
      </div>

      <div className="crop-preview-row">
        <div className="crop-thumb-box">
          {analysis?.cropped_image_b64 ? (
            <img src={analysis.cropped_image_b64} alt="Cropped Rice Leaf" />
          ) : (
            <div className="placeholder-text">
              Position the green crop box over a rice leaf and tap{" "}
              <strong>Analyze Crop</strong>.
            </div>
          )}
        </div>

        <div className="diagnosis-summary">
          <div className="diag-label-row">
            <span className={`severity-badge ${severity}`}>
              {analysis?.advisory?.severity || "Awaiting Scan"}
            </span>
            <span className="diag-conf">
              {analysis ? `${(analysis.top_confidence * 100).toFixed(1)}%` : "--%"}
            </span>
          </div>
          <h3 className="diag-title">
            {!analysis
              ? "No leaf analyzed yet"
              : analysis.is_uncertain
              ? `Uncertain (Top: ${analysis.raw_top_label})`
              : analysis.top_label}
          </h3>
          <p className="muted">
            {analysis
              ? analysis.advisory?.summary
              : "Supports Bacterial Blight, Blast, Brown Spot, and Tungro. Low-confidence scans (<60%) are flagged as Uncertain."}
          </p>
        </div>
      </div>

      <div className="probs-card">
        <div className="section-subtitle">Class Probabilities</div>
        <div className="probs-list">
          {probs.map((item) => {
            const pct = (item.confidence * 100).toFixed(1);
            return (
              <div key={item.label} className="prob-row">
                <span>{item.label}</span>
                <div className="bar-track">
                  <div className="bar-fill" style={{ width: `${pct}%` }} />
                </div>
                <span>{pct}%</span>
              </div>
            );
          })}
        </div>
      </div>

      <div className="advisory-box">
        <div className="section-subtitle">Recommended Action</div>
        <p className="advisory-text">
          {analysis?.advisory?.action || "Run an analysis to view field recommendations."}
        </p>
      </div>

      <div className="telegram-card">
        <div className="section-subtitle">Telegram Alert Dispatch</div>
        <div className="telegram-row">
          <input
            type="text"
            className="input"
            placeholder="Optional field note (e.g. Plot A - North)"
            value={fieldNote}
            onChange={(e) => onFieldNoteChange(e.target.value)}
          />
          <button
            className="btn btn-primary"
            disabled={!analysis || sendingTelegram}
            onClick={onSendTelegram}
          >
            {sendingTelegram ? "Sending..." : "Send to Telegram"}
          </button>
        </div>
        <div className="telegram-footer">
          <span className="muted" style={{ color: telegramStatus.color || undefined }}>
            {telegramStatus.text}
          </span>
          {queuedCount > 0 && (
            <button className="btn btn-ghost btn-xs" onClick={onFlushQueue}>
              Flush Queued ({queuedCount})
            </button>
          )}
        </div>
      </div>
    </section>
  );
}
