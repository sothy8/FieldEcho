import { test } from "node:test";
import assert from "node:assert/strict";
import { HISTORY_TURNS, assistantFromReply, buildHistory, canListen, userVoiceMessage } from "./chatMessages.js";

test("userVoiceMessage keeps the recording URL", () => {
  const m = userVoiceMessage("msg-1", "blob:http://localhost/abc");
  assert.deepEqual(m, {
    id: "msg-1", role: "user", voice: true, content: "", pending: true, audio_url: "blob:http://localhost/abc",
  });
  assert.equal(userVoiceMessage("msg-2").audio_url, "");
});

test("canListen: user voice message with a URL yes, typed user message no", () => {
  assert.equal(canListen(userVoiceMessage("a", "blob:x")), true);
  assert.equal(canListen({ id: "b", role: "user", content: "សួស្ដី" }), false);
  assert.equal(canListen({ id: "c", role: "assistant", content: "ចម្លើយ" }), true);
  assert.equal(canListen({ id: "d", role: "assistant", content: "error", error: true }), false);
  assert.equal(canListen({ id: "e", role: "assistant", content: "" }), false);
});

test("buildHistory drops pending/error messages, never sends audio_url, keeps the last turns", () => {
  const messages = [];
  for (let i = 0; i < 8; i += 1) {
    messages.push({ id: `u${i}`, role: "user", voice: true, content: `q${i}`, audio_url: "blob:x" });
    messages.push({ id: `a${i}`, role: "assistant", content: `a${i}`, audio_url: "/api/ai/audio/x.mp3" });
  }
  messages.push({ id: "p", role: "user", content: "", pending: true, audio_url: "blob:y" });
  messages.push({ id: "e", role: "assistant", content: "failed", error: true });
  const history = buildHistory(messages);
  assert.equal(history.length, HISTORY_TURNS);
  assert.equal(HISTORY_TURNS, 6);
  assert.deepEqual(history[history.length - 1], { role: "assistant", content: "a7" });
  assert.deepEqual(history[0], { role: "user", content: "q5" });
  for (const turn of history) assert.deepEqual(Object.keys(turn), ["role", "content"]);
});

test("assistantFromReply defaults", () => {
  assert.deepEqual(assistantFromReply({}), { role: "assistant", content: "", notice: "", audio_url: "", language: "km" });
  const full = assistantFromReply({ reply: "Hi", notice: "n", audio_url: "/a.mp3", language: "en" });
  assert.deepEqual(full, { role: "assistant", content: "Hi", notice: "n", audio_url: "/a.mp3", language: "en" });
});
