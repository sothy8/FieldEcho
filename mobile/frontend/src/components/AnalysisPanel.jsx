import React from "react";
import { useI18n, pickAdvisory, labelName } from "../i18n.jsx";

const DEFAULT_PROBS = [
  { label: "Bacterialblight", label_kh: "ជំងឺក្រៀមស្លឹកបាក់តេរី", confidence: 0 },
  { label: "Blast", label_kh: "ជំងឺប្លាស (ដំបៅស្លឹកស្រូវ)", confidence: 0 },
  { label: "Brownspot", label_kh: "ជំងឺចំណុចត្នោតលើស្លឹក", confidence: 0 },
  { label: "Tungro", label_kh: "ជំងឺទុងហ្គ្រោ (Tungro)", confidence: 0 },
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
  const { lang, t } = useI18n();
  const probs = analysis?.probabilities || DEFAULT_PROBS;
  const severity = (analysis?.advisory?.severity || "neutral").toLowerCase();
  const advisory = pickAdvisory(analysis, lang);

  return (
    <section className="panel analysis-panel">
      <div className="panel-header">
        <div>
          <h2>{t("analysis.title")}</h2>
          <p className="muted">EfficientNet-B0 TFLite (FP16)</p>
        </div>
        {analysis && <span className="chip">{analysis.inference_ms} ms</span>}
      </div>

      <div className="crop-preview-row">
        <div className="crop-thumb-box">
          {analysis?.cropped_image_b64 ? (
            <img src={analysis.cropped_image_b64} alt={t("analysis.cropAlt")} />
          ) : (
            <div className="placeholder-text">
              {t("analysis.placeholderPre")}
              <strong>{t("analysis.placeholderBtn")}</strong>
              {t("analysis.placeholderPost")}
            </div>
          )}
        </div>

        <div className="diagnosis-summary">
          <div className="diag-label-row">
            <span className={`severity-badge ${severity}`}>
              {advisory?.severity || t("analysis.awaiting")}
            </span>
            <span className="diag-conf">
              {analysis ? `${(analysis.top_confidence * 100).toFixed(1)}%` : "--%"}
            </span>
          </div>
          <h3 className="diag-title">
            {!analysis
              ? t("analysis.noLeaf")
              : analysis.is_uncertain
              ? t("analysis.uncertainTop", { label: labelName(analysis, analysis.raw_top_label, lang) })
              : lang === "km" && analysis.advisory_kh?.name
              ? analysis.advisory_kh.name
              : analysis.top_label}
          </h3>
          <p className="muted">
            {analysis ? advisory?.summary : t("analysis.supports")}
          </p>
        </div>
      </div>

      <div className="probs-card">
        <div className="section-subtitle">{t("analysis.probs")}</div>
        <div className="probs-list">
          {probs.map((item) => {
            const pct = (item.confidence * 100).toFixed(1);
            return (
              <div key={item.label} className="prob-row">
                <span>{lang === "km" && item.label_kh ? item.label_kh : item.label}</span>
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
        <div className="section-subtitle">{t("analysis.action")}</div>
        <p className="advisory-text">
          {advisory?.action || t("analysis.actionDefault")}
        </p>
      </div>

      <div className="telegram-card">
        <div className="section-subtitle">{t("analysis.dispatch")}</div>
        <div className="telegram-row">
          <input
            type="text"
            className="input"
            placeholder={t("analysis.notePlaceholder")}
            value={fieldNote}
            onChange={(e) => onFieldNoteChange(e.target.value)}
          />
          <button
            className="btn btn-primary"
            disabled={!analysis || sendingTelegram}
            onClick={onSendTelegram}
          >
            {sendingTelegram ? t("analysis.sending") : t("analysis.send")}
          </button>
        </div>
        <div className="telegram-footer">
          <span className="muted" style={{ color: telegramStatus.color || undefined }}>
            {telegramStatus.text}
          </span>
          {queuedCount > 0 && (
            <button className="btn btn-ghost btn-xs" onClick={onFlushQueue}>
              {t("analysis.flush", { count: queuedCount })}
            </button>
          )}
        </div>
      </div>
    </section>
  );
}
