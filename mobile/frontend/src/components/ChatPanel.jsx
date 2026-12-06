import React, { useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import { useI18n } from "../i18n.jsx";
import { assistantFromReply, buildHistory, canListen, userVoiceMessage } from "../chatMessages.js";

// Fixed demo prompts (2 Khmer, 1 English); the AI replies in the language of the question.
const SUGGESTED_QUESTIONS = [
  "តើស្លឹកស្រូវនេះមានជំងឺអ្វី?",
  "តើខ្ញុំគួរព្យាបាលជំងឺនេះយ៉ាងដូចម្ដេច?",
  "How can I prevent this disease?",
];
const MAX_RECORDING_MS = 60000;
const RECORDING_FORMATS = [
  { mimeType: "audio/webm;codecs=opus", ext: "webm" },
  { mimeType: "audio/ogg;codecs=opus", ext: "ogg" },
  { mimeType: "audio/mp4", ext: "m4a" },
];

function pickRecordingFormat() {
  if (typeof window.MediaRecorder === "undefined") return null;
  if (typeof window.MediaRecorder.isTypeSupported !== "function") return null;
  return RECORDING_FORMATS.find((f) => window.MediaRecorder.isTypeSupported(f.mimeType)) || null;
}

let nextMessageId = 1;
const newId = () => `msg-${nextMessageId++}`;

export default function ChatPanel({ open, onClose, analysis, aiHealth, onReply }) {
  const { lang, t } = useI18n();
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [recording, setRecording] = useState(false);
  const [recordSeconds, setRecordSeconds] = useState(0);
  const [micErrorKey, setMicErrorKey] = useState("");
  const [playingId, setPlayingId] = useState(null);
  const [loadingAudioId, setLoadingAudioId] = useState(null);

  const messagesRef = useRef(messages);
  const audioRef = useRef(null);
  const currentAudioIdRef = useRef(null);
  const recorderRef = useRef(null);
  const timersRef = useRef({ tick: null, stop: null });
  const listRef = useRef(null);
  const objectUrlsRef = useRef([]); // blob: URLs of the user's own recordings, revoked on unmount

  messagesRef.current = messages;

  const updateMessage = (id, patch) =>
    setMessages((list) => list.map((m) => (m.id === id ? { ...m, ...patch } : m)));

  const clearRecordTimers = () => {
    clearInterval(timersRef.current.tick);
    clearTimeout(timersRef.current.stop);
    timersRef.current = { tick: null, stop: null };
  };

  const stopRecording = (discard = false) => {
    const active = recorderRef.current;
    if (!active) return;
    active.discard = discard;
    if (active.recorder.state !== "inactive") active.recorder.stop();
  };

  const stopAudio = () => {
    if (audioRef.current) audioRef.current.pause();
    setPlayingId(null);
  };

  useEffect(() => {
    if (!open) {
      stopRecording(true);
      stopAudio();
    }
  }, [open]);

  useEffect(
    () => () => {
      stopRecording(true);
      clearRecordTimers();
      if (audioRef.current) audioRef.current.pause();
      objectUrlsRef.current.forEach((url) => URL.revokeObjectURL(url));
      objectUrlsRef.current = [];
    },
    []
  );

  useEffect(() => {
    if (open && listRef.current) listRef.current.scrollTop = listRef.current.scrollHeight;
  }, [messages, open]);

  const playAudio = (id, url, userInitiated) => {
    if (!audioRef.current) audioRef.current = new Audio();
    const audio = audioRef.current;
    if (currentAudioIdRef.current === id && audio.paused && !audio.ended && audio.currentTime > 0) {
      setPlayingId(id);
      audio.play().catch(() => setPlayingId(null));
      return;
    }
    audio.pause();
    currentAudioIdRef.current = id;
    audio.onended = () => setPlayingId((p) => (p === id ? null : p));
    audio.onerror = () => {
      setPlayingId((p) => (p === id ? null : p));
      if (userInitiated) updateMessage(id, { audioError: t("chat.audioFailed") });
    };
    audio.src = url;
    setPlayingId(id);
    audio.play().catch(() => {
      // Autoplay may be blocked by the browser; the Listen button still works.
      setPlayingId((p) => (p === id ? null : p));
      if (userInitiated) updateMessage(id, { audioError: t("chat.audioFailed") });
    });
  };

  const handleListen = async (msg) => {
    if (playingId === msg.id) {
      if (audioRef.current) audioRef.current.pause();
      setPlayingId(null);
      return;
    }
    let url = msg.audio_url;
    if (!url && msg.role === "user") return; // a user bubble only replays its own recording, never TTS
    updateMessage(msg.id, { audioError: "" });
    if (!url) {
      setLoadingAudioId(msg.id);
      try {
        const res = await api("/api/ai/tts", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ text: msg.content, language: msg.language || "auto" }),
        });
        url = res.audio_url;
        updateMessage(msg.id, { audio_url: url });
      } catch (err) {
        updateMessage(msg.id, { audioError: err.message });
        return;
      } finally {
        setLoadingAudioId(null);
      }
    }
    if (url) playAudio(msg.id, url, true);
  };

  const sendText = async (text) => {
    const question = text.trim();
    if (!question || busy || recording) return;
    const history = buildHistory(messagesRef.current);
    const pendingId = newId();
    setMessages((list) => [
      ...list,
      { id: newId(), role: "user", content: question },
      { id: pendingId, role: "assistant", content: "", pending: true },
    ]);
    setInput("");
    setBusy(true);
    try {
      const reply = await api("/api/ai/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: question, history, language: "auto", speak: true }),
      });
      onReply?.(reply);
      updateMessage(pendingId, { ...assistantFromReply(reply), pending: false });
    } catch (err) {
      updateMessage(pendingId, { pending: false, error: true, content: t("chat.error", { error: err.message }) });
    } finally {
      setBusy(false);
    }
  };

  const sendVoice = async (blob, ext) => {
    const history = buildHistory(messagesRef.current);
    const userId = newId();
    const pendingId = newId();
    const audioUrl = URL.createObjectURL(blob);
    objectUrlsRef.current.push(audioUrl);
    setMessages((list) => [
      ...list,
      userVoiceMessage(userId, audioUrl),
      { id: pendingId, role: "assistant", voice: true, content: "", pending: true },
    ]);
    setBusy(true);
    const form = new FormData();
    form.append("file", blob, `voice.${ext}`);
    form.append("history", JSON.stringify(history));
    form.append("language", "auto");
    form.append("speak", "true");
    try {
      const reply = await api("/api/ai/chat/voice", { method: "POST", body: form });
      onReply?.(reply);
      updateMessage(userId, { pending: false, content: reply.transcript || "" });
      updateMessage(pendingId, { ...assistantFromReply(reply), pending: false });
      if (reply.audio_url) playAudio(pendingId, reply.audio_url, false);
    } catch (err) {
      updateMessage(userId, { pending: false });
      updateMessage(pendingId, { pending: false, error: true, content: t("chat.error", { error: err.message }) });
    } finally {
      setBusy(false);
    }
  };

  const micBlockedKey =
    !window.isSecureContext || !navigator.mediaDevices
      ? "chat.micInsecure"
      : aiHealth?.asr && aiHealth.asr.online === false
      ? "chat.micAsrOffline"
      : "";

  const startRecording = async () => {
    if (micBlockedKey || busy) return;
    const format = pickRecordingFormat();
    if (!format) {
      setMicErrorKey("chat.micUnsupported");
      return;
    }
    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (_) {
      setMicErrorKey("chat.micDenied");
      return;
    }
    setMicErrorKey("");
    stopAudio();

    let recorder;
    try {
      recorder = new window.MediaRecorder(stream, { mimeType: format.mimeType });
    } catch (_) {
      stream.getTracks().forEach((track) => track.stop());
      setMicErrorKey("chat.micUnsupported");
      return;
    }
    const chunks = [];
    const active = { recorder, discard: false };
    recorder.ondataavailable = (e) => {
      if (e.data && e.data.size) chunks.push(e.data);
    };
    recorder.onstop = () => {
      stream.getTracks().forEach((track) => track.stop());
      clearRecordTimers();
      setRecording(false);
      if (recorderRef.current === active) recorderRef.current = null;
      if (active.discard) return;
      const blob = new Blob(chunks, { type: format.mimeType });
      if (blob.size) sendVoice(blob, format.ext);
    };
    recorderRef.current = active;
    recorder.start();
    setRecording(true);
    setRecordSeconds(0);
    const startedAt = Date.now();
    timersRef.current.tick = setInterval(
      () => setRecordSeconds(Math.floor((Date.now() - startedAt) / 1000)),
      250
    );
    timersRef.current.stop = setTimeout(() => stopRecording(false), MAX_RECORDING_MS);
  };

  const handleMic = () => {
    if (recording) stopRecording(false);
    else startRecording();
  };

  if (!open) return null;

  const aiState = !aiHealth ? "checking" : aiHealth.ai_online ? "online" : "offline";
  const aiLabel =
    aiState === "checking" ? t("chat.checking") : aiState === "online" ? t("chat.online") : t("chat.offline");
  const diagName = !analysis
    ? t("chat.noScan")
    : analysis.is_uncertain
    ? t("chat.uncertain")
    : (lang === "km" && analysis.advisory_kh?.name) || analysis.top_label;
  const diagPct = analysis ? `${(analysis.top_confidence * 100).toFixed(0)}%` : "";
  const hintKey = recording ? "" : micBlockedKey || micErrorKey;

  return (
    <div className="chat-layer">
      <div className="chat-backdrop" onClick={onClose} />
      <aside className="chat-drawer" role="dialog" aria-label={t("chat.title")}>
        <header className="chat-header">
          <div className="chat-header-main">
            <div className="chat-title">{t("chat.title")}</div>
            <div className="chat-header-meta">
              <span className="chip chat-diag-chip">
                {diagName}
                {diagPct && <strong> {diagPct}</strong>}
              </span>
              <span className={`chat-ai-badge ${aiState}`}>
                <span className="dot" />
                {aiLabel}
              </span>
            </div>
          </div>
          <button className="btn btn-ghost btn-xs" onClick={onClose} aria-label={t("chat.close")}>
            ✕
          </button>
        </header>

        <div className="chat-messages" ref={listRef}>
          <div className="chat-bubble assistant">{t("chat.greeting")}</div>
          {messages.map((m) =>
            m.role === "user" ? (
              <div key={m.id} className="chat-bubble user">
                <div className="chat-text">{m.voice ? `🎤 ${m.content || t("chat.voiceMessage")}` : m.content}</div>
                {canListen(m) && (
                  <div className="chat-bubble-actions">
                    <button
                      className={`chat-listen-btn ${playingId === m.id ? "playing" : ""}`}
                      onClick={() => handleListen(m)}
                    >
                      {playingId === m.id ? `❚❚ ${t("chat.pause")}` : `▶ ${t("chat.listen")}`}
                    </button>
                    {m.audioError && <span className="chat-audio-error">{m.audioError}</span>}
                  </div>
                )}
              </div>
            ) : (
              <div
                key={m.id}
                className={`chat-bubble assistant ${m.error ? "error" : ""}`}
                lang={m.language || undefined}
              >
                {m.pending ? (
                  <span className="chat-typing">{m.voice ? t("chat.transcribing") : t("chat.thinking")}</span>
                ) : (
                  <>
                    <div className="chat-text">{m.content}</div>
                    {m.notice && <div className="chat-notice">{m.notice}</div>}
                    {canListen(m) && (
                      <div className="chat-bubble-actions">
                        <button
                          className={`chat-listen-btn ${playingId === m.id ? "playing" : ""}`}
                          disabled={loadingAudioId === m.id}
                          onClick={() => handleListen(m)}
                        >
                          {loadingAudioId === m.id
                            ? t("chat.preparingAudio")
                            : playingId === m.id
                            ? `❚❚ ${t("chat.pause")}`
                            : `▶ ${t("chat.listen")}`}
                        </button>
                        {m.audioError && <span className="chat-audio-error">{m.audioError}</span>}
                      </div>
                    )}
                  </>
                )}
              </div>
            )
          )}
        </div>

        <div className="chat-suggestions" aria-label={t("chat.suggested")}>
          {SUGGESTED_QUESTIONS.map((q) => (
            <button
              key={q}
              className="chat-suggest-chip"
              disabled={busy || recording}
              onClick={() => sendText(q)}
            >
              {q}
            </button>
          ))}
        </div>

        <form
          className="chat-composer"
          onSubmit={(e) => {
            e.preventDefault();
            sendText(input);
          }}
        >
          <button
            type="button"
            className={`chat-mic-btn ${recording ? "recording" : ""}`}
            disabled={!recording && (!!micBlockedKey || busy)}
            onClick={handleMic}
            title={recording ? t("chat.stopTitle") : hintKey ? t(hintKey) : t("chat.micTitle")}
            aria-label={recording ? t("chat.stopTitle") : t("chat.micTitle")}
          >
            {recording ? "■" : "🎤"}
          </button>
          <input
            className="input chat-input"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder={t("chat.placeholder")}
            disabled={recording}
          />
          <button type="submit" className="btn btn-primary btn-sm" disabled={busy || recording || !input.trim()}>
            {t("chat.send")}
          </button>
        </form>
        {(recording || hintKey) && (
          <div className={`chat-hint ${recording ? "recording" : ""}`}>
            {recording ? t("chat.recording", { seconds: recordSeconds }) : t(hintKey)}
          </div>
        )}
      </aside>
    </div>
  );
}
