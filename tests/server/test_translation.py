"""Text translation validation and loopback Ollama contracts."""
import pytest

from app import app
from scriber.providers import local_ollama

HEADERS = {"X-Scriber": "1"}
PAGE = {"engine": "ollama_local", "model": "text:small", "source": "en", "target": "es", "text": "A page.\n\nSecond paragraph."}


def test_translation_requires_mutation_guard_and_json(monkeypatch):
    monkeypatch.setattr(local_ollama, "translate", lambda *args: pytest.fail("Called translation"))
    with app.test_client() as client:
        assert client.post("/api/translate", json=PAGE).status_code == 403
        assert client.post("/api/translate", headers=HEADERS, data=PAGE).status_code == 400
        response = client.post("/api/translate", headers=HEADERS, data=b"x" * (3 * 1024 * 1024 + 1), content_type="application/json")
        assert response.status_code == 413


@pytest.mark.parametrize("override", [
    {"engine": "local"}, {"engine": []}, {"text": " "}, {"text": "x" * 200_001}, {"text": {"page": "TEXT"}},
    {"source": "unknown"}, {"source": None}, {"target": []}, {"target": "auto"}, {"target": "en"},
    {"model": ""}, {"model": "text:cloud"}, {"model": "invalid model"},
    {"api_key": "ignored"}, {"url": "https://example.test/"}, {"image": "data:image/png;base64,abc"},
])
def test_translation_rejects_bad_fields_before_inference(monkeypatch, override):
    monkeypatch.setattr(local_ollama, "translate", lambda *args: pytest.fail("Called translation"))
    with app.test_client() as client:
        response = client.post("/api/translate", headers=HEADERS, json=PAGE | override)
        assert response.status_code == 400 and response.json["error"]


def test_local_translation_accepts_text_only_model_and_checks_metadata(monkeypatch):
    calls = []

    def fake_transport(method, path, payload=None):
        calls.append((method, path, payload))
        if path == "/api/tags":
            return {"models": [{"name": "text:small"}, {"name": "private:tag"}]}
        if path == "/api/show":
            if payload["model"] == "private:tag":
                return {"remote_model": "remote"}
            return {"capabilities": ["completion"]}
        return {"message": {"content": "Una página.\n\nSegundo párrafo."}, "done_reason": "stop"}

    monkeypatch.setattr(local_ollama, "_get_json", fake_transport)
    with app.test_client() as client:
        response = client.post("/api/translate", headers=HEADERS, json=PAGE)
        assert response.status_code == 200 and response.json == {"text": "Una página.\n\nSegundo párrafo."}
        _, _, chat = calls[-1]
        assert chat["model"] == "text:small" and chat["stream"] is False and "tools" not in chat
        system, user = chat["messages"]
        assert system["role"] == "system" and "Spanish" in system["content"] and "English" in system["content"]
        assert user == {"role": "user", "content": PAGE["text"]}
        response = client.post("/api/translate", headers=HEADERS, json=PAGE | {"model": "private:tag"})
        assert response.status_code == 503
        assert sum(path == "/api/chat" for _, path, _ in calls) == 1


@pytest.mark.parametrize("value", [" ", "x" * 200_001])
def test_translation_rejects_empty_or_oversized_results(monkeypatch, value):
    monkeypatch.setattr(local_ollama, "translate", lambda *args: value)
    with app.test_client() as client:
        response = client.post("/api/translate", headers=HEADERS, json=PAGE)
        assert response.status_code == 503 and "empty or oversized" in response.json["error"]
