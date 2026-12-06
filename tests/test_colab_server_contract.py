"""Contract test: the notebook's Colab server and backend.ai_client_service.AiClient agree (D2).

The %%writefile cell of notebooks/fieldecho_ai_server_colab.ipynb is imported from tmp_path with its
model helpers replaced by fakes, so no torch/transformers model is loaded.
"""
from __future__ import annotations

import importlib.util
import sys
from types import SimpleNamespace

import pytest
import requests
from fastapi.testclient import TestClient

from conftest import ROOT_DIR, TEST_SECRET

nbformat = pytest.importorskip("nbformat")

NOTEBOOK = ROOT_DIR / "notebooks" / "fieldecho_ai_server_colab.ipynb"
WRITEFILE = "%%writefile /content/fieldecho_ai_server.py"
WEBM_BYTES = b"\x1aE\xdf\xa3fake-webm-opus"
UNDECODABLE = b"not audio at all"
KM_TRANSCRIPT = "តើខ្ញុំគួរធ្វើអ្វី?"
KM_REPLY = "សូមដកស្លឹកដែលឆ្លងចេញ។"


def _server_source() -> str:
    nb = nbformat.read(NOTEBOOK, as_version=4)
    cells = [c for c in nb.cells if c.cell_type == "code" and c.source.startswith(WRITEFILE)]
    assert len(cells) == 1, "the notebook must have exactly one %%writefile server cell"
    return cells[0].source.split("\n", 1)[1]


@pytest.fixture
def colab(tmp_path, monkeypatch):
    path = tmp_path / "fieldecho_ai_server.py"
    path.write_text(_server_source(), encoding="utf-8")
    monkeypatch.setenv("FIELDECHO_AI_SECRET", TEST_SECRET)
    spec = importlib.util.spec_from_file_location("fieldecho_ai_server", path)
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, "fieldecho_ai_server", module)
    spec.loader.exec_module(module)

    calls = SimpleNamespace(decode=[], transcribe=[], generate=[])

    def fake_decode(data):
        calls.decode.append(data)
        if data == UNDECODABLE:
            raise ValueError("Soundfile is either not in the correct format or is malformed")
        return [0.0] * (module.SAMPLE_RATE * 2)  # 2 s of audio

    def fake_transcribe(audio, language):
        calls.transcribe.append(language)
        if language == "en":
            return {"text": "How do I treat blast?", "language": "en", "language_probability": 1.0}
        return {"text": KM_TRANSCRIPT, "language": "km", "language_probability": 0.93}

    def fake_generate(messages, max_new_tokens):
        calls.generate.append((messages, max_new_tokens))
        return f"  {KM_REPLY}  "

    monkeypatch.setattr(module, "decode_audio", fake_decode)
    monkeypatch.setattr(module, "transcribe", fake_transcribe)
    monkeypatch.setattr(module, "generate_reply", fake_generate)
    module.STATE.update(ready=True, device="cuda")
    return SimpleNamespace(module=module, client=TestClient(module.app), calls=calls)


def _headers(secret: str = TEST_SECRET) -> dict[str, str]:
    return {"X-FieldEcho-Secret": secret}


def _route_requests_into(monkeypatch, client: TestClient) -> None:
    """Send backend.ai_client_service's requests.get/post for http://ai.test to the notebook app."""
    import backend.ai_client_service as ai_mod

    def path_of(url: str) -> str:
        assert url.startswith("http://ai.test/"), url
        return url[len("http://ai.test"):]

    def fake_get(url, headers=None, timeout=None):
        return client.get(path_of(url), headers=headers)

    def fake_post(url, headers=None, timeout=None, **kwargs):
        return client.post(path_of(url), headers=headers, **{k: v for k, v in kwargs.items() if v is not None})

    monkeypatch.setattr(
        ai_mod,
        "requests",
        SimpleNamespace(get=fake_get, post=fake_post, RequestException=requests.RequestException),
    )


# ── Server side ──────────────────────────────────────────────────────────────

def test_server_module_imports_without_heavy_libraries(colab):
    assert "torch" not in vars(colab.module)
    assert "transformers" not in vars(colab.module)


def test_secret_header_matches_backend_client(colab):
    from backend.ai_client_service import SECRET_HEADER

    assert colab.module.SECRET_HEADER == SECRET_HEADER


@pytest.mark.parametrize("headers", [{}, _headers("wrong-secret"), _headers("")])
def test_every_route_rejects_missing_or_wrong_secret(colab, headers):
    responses = [
        colab.client.get("/health", headers=headers),
        colab.client.post("/asr", headers=headers, files={"file": ("q.webm", WEBM_BYTES, "audio/webm")}),
        colab.client.post("/chat", headers=headers, json={"messages": [{"role": "user", "content": "hi"}]}),
    ]
    for resp in responses:
        assert resp.status_code == 401
        assert resp.json() == {"detail": "unauthorized"}
    assert colab.calls.transcribe == [] and colab.calls.generate == []


def test_empty_server_secret_rejects_everything(colab, monkeypatch):
    monkeypatch.setattr(colab.module, "SECRET", "")
    assert colab.client.get("/health", headers=_headers("")).status_code == 401
    assert colab.client.get("/health", headers=_headers()).status_code == 401


def test_docs_are_not_exposed(colab):
    assert colab.client.get("/docs").status_code == 404
    assert colab.client.get("/openapi.json").status_code == 404


def test_health_fields(colab):
    resp = colab.client.get("/health", headers=_headers())
    assert resp.status_code == 200
    assert resp.json() == {
        "ok": True,
        "ready": True,
        "device": "cuda",
        "asr_model": "seanghay/whisper-small-khmer-v2",
        "lid_model": "openai/whisper-small",
        "llm_model": "SeaLLMs/SeaLLMs-v3-1.5B-Chat",
    }


def test_health_reports_not_ready_before_models_load(colab):
    colab.module.STATE["ready"] = False
    data = colab.client.get("/health", headers=_headers()).json()
    assert data["ok"] is True and data["ready"] is False
    resp = colab.client.post("/chat", headers=_headers(), json={"messages": [{"role": "user", "content": "hi"}]})
    assert resp.status_code == 500


def test_asr_returns_contract_fields(colab):
    resp = colab.client.post(
        "/asr",
        headers=_headers(),
        files={"file": ("voice.ogg", b"OggS-opus-bytes", "audio/ogg")},
        data={"language": "auto"},
    )
    assert resp.status_code == 200
    assert resp.json() == {"text": KM_TRANSCRIPT, "language": "km", "language_probability": 0.93, "duration_s": 2.0}
    assert colab.calls.decode == [b"OggS-opus-bytes"]
    assert colab.calls.transcribe == ["auto"]


@pytest.mark.parametrize("form, expected", [({"language": "en"}, "en"), ({"language": "km"}, "km"),
                                            ({"language": "fr"}, "auto"), ({}, "auto")])
def test_asr_language_form_value(colab, form, expected):
    resp = colab.client.post("/asr", headers=_headers(), files={"file": ("q.webm", WEBM_BYTES, "audio/webm")}, data=form)
    assert resp.status_code == 200
    assert colab.calls.transcribe == [expected]


@pytest.mark.parametrize("files", [{"file": ("q.webm", b"", "audio/webm")}, None])
def test_asr_empty_audio_is_400(colab, files):
    resp = colab.client.post("/asr", headers=_headers(), files=files, data={"language": "auto"})
    assert resp.status_code == 400
    assert colab.calls.transcribe == []


def test_asr_undecodable_audio_is_400(colab):
    resp = colab.client.post("/asr", headers=_headers(), files={"file": ("q.webm", UNDECODABLE, "audio/webm")})
    assert resp.status_code == 400
    assert colab.calls.transcribe == []


def test_chat_returns_reply(colab):
    messages = [
        {"role": "system", "content": "Answer ONLY in Khmer."},
        {"role": "assistant", "content": "សួស្ដី"},
        {"role": "user", "content": "តើខ្ញុំគួរធ្វើអ្វី?"},
    ]
    resp = colab.client.post("/chat", headers=_headers(), json={"messages": messages, "max_new_tokens": 256})
    assert resp.status_code == 200
    data = resp.json()
    assert data["reply"] == KM_REPLY
    assert isinstance(data["elapsed_ms"], int)
    assert colab.calls.generate == [(messages, 256)]


@pytest.mark.parametrize("requested, used", [(5, 32), (9999, 512), (128, 128)])
def test_chat_clamps_max_new_tokens(colab, requested, used):
    body = {"messages": [{"role": "user", "content": "hi"}], "max_new_tokens": requested}
    assert colab.client.post("/chat", headers=_headers(), json=body).status_code == 200
    assert colab.calls.generate[-1][1] == used


@pytest.mark.parametrize("messages", [[], [{"role": "user", "content": "   "}], [{"role": "system", "content": "x"}]])
def test_chat_empty_messages_is_400(colab, messages):
    resp = colab.client.post("/chat", headers=_headers(), json={"messages": messages, "max_new_tokens": 64})
    assert resp.status_code == 400
    assert colab.calls.generate == []


# ── Laptop client against the notebook server ────────────────────────────────

def test_ai_client_parses_notebook_server_responses(colab, monkeypatch):
    from backend.ai_client_service import AiClient

    _route_requests_into(monkeypatch, colab.client)
    client = AiClient()

    health = client.health(force=True)
    assert health["ai_online"] is True and health["detail"] is None
    assert health["asr"]["online"] is True and health["llm"]["online"] is True

    result = client.transcribe(WEBM_BYTES, "question.webm", language="auto")
    assert result == {"text": KM_TRANSCRIPT, "language": "km", "language_probability": 0.93, "duration_s": 2.0}
    assert colab.calls.decode[-1] == WEBM_BYTES

    english = client.transcribe(b"OggS-opus-bytes", "voice.ogg", language="en")
    assert english["language"] == "en" and english["text"] == "How do I treat blast?"

    messages = [{"role": "system", "content": "Answer ONLY in Khmer."}, {"role": "user", "content": "សួស្ដី"}]
    assert client.generate(messages, max_new_tokens=256) == KM_REPLY
    assert colab.calls.generate[-1] == (messages, 256)


def test_ai_client_treats_server_400_audio_as_empty_transcript(colab, monkeypatch):
    from backend.ai_client_service import AiClient

    _route_requests_into(monkeypatch, colab.client)
    client = AiClient()
    result = client.transcribe(UNDECODABLE, "question.webm")
    assert result["text"] == "" and result["language"] == "km"
    assert client.asr_available() is True  # a bad clip does not mark the server offline


def test_ai_client_wrong_secret_is_unauthorized(colab, monkeypatch):
    from backend.ai_client_service import AiClient, AiUnavailable

    _route_requests_into(monkeypatch, colab.client)
    monkeypatch.setenv("AI_SERVER_SECRET", "wrong-secret")
    client = AiClient()
    health = client.health(force=True)
    assert health["ai_online"] is False and health["detail"] == "unauthorized"
    assert "wrong-secret" not in repr(health)
    with pytest.raises(AiUnavailable) as exc:
        client.generate([{"role": "user", "content": "hi"}])
    assert exc.value.reason == "unauthorized"


def test_ai_client_reports_not_ready_server_offline(colab, monkeypatch):
    from backend.ai_client_service import AiClient

    _route_requests_into(monkeypatch, colab.client)
    colab.module.STATE["ready"] = False
    health = AiClient().health(force=True)
    assert health["ai_online"] is False and health["detail"] == "not_ready"
