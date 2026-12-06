// Pure chat-message helpers (no React), shared by ChatPanel and tested with `npm test` (node --test).

export const HISTORY_TURNS = 6;

export function buildHistory(messages) {
  return messages
    .filter((m) => !m.pending && !m.error && m.content)
    .map((m) => ({ role: m.role, content: m.content }))
    .slice(-HISTORY_TURNS);
}

export function assistantFromReply(reply) {
  return {
    role: "assistant",
    content: reply.reply || "",
    notice: reply.notice || "",
    audio_url: reply.audio_url || "",
    language: reply.language || "km",
  };
}

// The user's own recording, played back from a local object URL (never sent to the backend again).
export function userVoiceMessage(id, audioUrl) {
  return { id, role: "user", voice: true, content: "", pending: true, audio_url: audioUrl || "" };
}

// Whether a bubble gets a Listen button: assistant replies with text (TTS on demand), user voice recordings.
export function canListen(m) {
  if (m.role === "user") return !!m.audio_url;
  return !m.error && !!m.content;
}
