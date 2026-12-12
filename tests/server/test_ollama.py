"""Cloud contract/unit tests use fake HTTP transport, NOT live inference."""
import base64
import http.client
import io
import json

import pytest
from PIL import Image

from app import app

HEADERS = {"X-Scriber": "1"}


def upload(client, **fields):
    data = {"files": (io.BytesIO(b"not decoded yet"), "scan.png"), **fields}
    return client.post("/api/ocr", headers=HEADERS, data=data)


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("OLLAMA_API_KEY", raising=False)
    app.config.update(TESTING=True)
    return app.test_client()


@pytest.mark.parametrize("consent", [None, "false", "True", "1", ""])
def test_cloud_requires_explicit_consent_before_decode(client, cloud, monkeypatch, consent):
    monkeypatch.setattr(Image, "open", lambda *a, **k: pytest.fail("Decoded before consent"))
    fields = {"engine": "ollama"}
    if consent is not None:
        fields["cloud_consent"] = consent
    response = upload(client, **fields)
    assert response.status_code == 400
    assert "consent" in response.json["error"].lower()
    assert cloud["calls"] == []


@pytest.mark.parametrize("key", [None, "", "   "])
def test_cloud_missing_key_rejected_before_decode(client, cloud, monkeypatch, key):
    monkeypatch.delenv("OLLAMA_API_KEY", raising=False)
    monkeypatch.setattr(Image, "open", lambda *a, **k: pytest.fail("Decoded before key check"))
    if key is not None:
        monkeypatch.setenv("OLLAMA_API_KEY", key)
    response = upload(client, engine="ollama", cloud_consent="true")
    assert response.status_code == 503
    assert "configured" in response.json["error"].lower()
    assert cloud["calls"] == []


def test_invalid_engine_rejected(client):
    response = upload(client, engine="remote")
    assert response.status_code == 400
    assert "engine" in response.json["error"].lower()


def test_health_cloud_availability_never_exposes_key(client, monkeypatch):
    monkeypatch.setenv("OLLAMA_API_KEY", "secret-test-key")
    response = client.get("/api/health")
    assert response.json["engines"]["ollama"] == {"available": True, "model": "gemma4:31b"}
    assert b"secret-test-key" not in response.data

@pytest.fixture
def cloud(monkeypatch):
    """In-memory HTTP transport; never contacts Ollama or performs inference."""
    state = {"calls": [], "read_sizes": [], "responses": [(200, json.dumps({"message": {"content": "Hello\n\nПривет"}}).encode())]}

    class Response(io.BytesIO):
        status: int

        def read(self, size: int | None = -1):
            state["read_sizes"].append(size)
            return super().read(size)

    class Connection:
        def __init__(self, host, timeout):
            assert host == "ollama.com"
            assert timeout == 120

        def request(self, method, path, body, headers):
            state["calls"].append((method, path, json.loads(body), headers))

        def getresponse(self):
            value = state["responses"].pop(0)
            if isinstance(value, Exception):
                raise value
            status, body = value
            response = Response(body)
            response.status = status
            return response

        def close(self):
            pass

    monkeypatch.setattr(http.client, "HTTPSConnection", Connection)
    monkeypatch.setenv("OLLAMA_API_KEY", "secret-test-key")
    return state


def test_cloud_translation_uses_text_only_messages(client, cloud):
    fields = {"engine":"ollama", "model":"gemma4:custom", "text":"Bonjour", "source":"fr", "target":"en"}
    assert client.post("/api/translate", headers=HEADERS, json=fields).status_code == 400
    assert not cloud["calls"]
    response = client.post("/api/translate", headers=HEADERS, json={**fields, "cloud_consent":True})
    assert response.status_code == 200 and response.json == {"text":"Hello\n\nПривет"}
    [(method, path, body, headers)] = cloud["calls"]
    assert (method, path, headers["Authorization"]) == ("POST", "/api/chat", "Bearer secret-test-key")
    assert body["model"] == "gemma4:custom" and body["messages"][-1] == {"role":"user", "content":"Bonjour"}
    assert body["messages"][0]["role"] == "system" and "English" in body["messages"][0]["content"]


def encoded_image(fmt="PNG", size=(80, 40), orientation=None):
    image = Image.new("RGB", size, "white")
    image.paste("red", (0, 0, size[0] // 2, size[1]))
    image.paste("blue", (size[0] // 2, 0, size[0], size[1]))
    output = io.BytesIO()
    exif = Image.Exif()
    if orientation:
        exif[274] = orientation
    image.save(output, fmt, exif=exif)
    return output.getvalue()


@pytest.mark.parametrize("fmt", ["JPEG", "PNG", "WEBP", "HEIF"])
def test_cloud_uses_oriented_resized_jpeg_before_preview(client, cloud, fmt):
    response = client.post("/api/ocr", headers=HEADERS, data={
        "engine": "ollama", "cloud_consent": "true",
        "files": (io.BytesIO(encoded_image(fmt, (3200, 160), 6)), "scan." + fmt.lower()),
    })
    assert response.json["errors"] == []
    encoded = cloud["calls"][0][2]["messages"][0]["images"][0]
    image = Image.open(io.BytesIO(base64.b64decode(encoded)))
    assert image.format == "JPEG"
    # pillow-heif normalizes this generated file's orientation to 1 on save.
    assert image.size == ((3000, 150) if fmt == "HEIF" else (150, 3000))
    if fmt != "HEIF":
        assert image.getpixel((75, 50))[0] > 240  # red left becomes red top
        assert image.getpixel((75, 2950))[2] > 240
    preview = Image.open(io.BytesIO(base64.b64decode(response.json["pages"][0]["preview"].split(",")[1])))
    assert preview.size == ((2000, 100) if fmt == "HEIF" else (100, 2000))


@pytest.mark.parametrize("status,label", [(401, "authentication"), (403, "authentication"),
    (429, "rate limit"), (500, "unavailable"), (302, "unavailable")])
def test_cloud_http_failures_sanitized_per_file_no_retry(client, cloud, status, label):
    cloud["responses"] = [(status, b'{"error":"secret-test-key private upstream prompt"}')]
    response = client.post("/api/ocr", headers=HEADERS, data={
        "engine": "ollama", "cloud_consent": "true",
        "files": (io.BytesIO(encoded_image()), "scan.png"),
    })
    assert response.status_code == 200
    assert response.json["pages"] == []
    error = response.json["errors"][0]
    assert error["filename"] == "scan.png"
    assert label in error["error"].lower()
    assert "secret-test-key" not in response.text
    assert "upstream prompt" not in response.text
    assert len(cloud["calls"]) == 1


@pytest.mark.parametrize("failure,label", [
    (TimeoutError("secret-test-key private upstream prompt"), "timed out"),
    (OSError("secret-test-key private upstream prompt"), "connection"),
    (http.client.HTTPException("secret-test-key private upstream prompt"), "connection"),
])
def test_cloud_transport_failure_is_sanitized(client, cloud, failure, label):
    cloud["responses"] = [failure]
    response = client.post("/api/ocr", headers=HEADERS, data={
        "engine": "ollama", "cloud_consent": "true",
        "files": (io.BytesIO(encoded_image()), "scan.png"),
    })
    assert response.status_code == 200
    assert response.json["pages"] == []
    assert label in response.json["errors"][0]["error"].lower()
    assert "secret-test-key" not in response.text
    assert "upstream prompt" not in response.text
    assert len(cloud["calls"]) == 1


@pytest.mark.parametrize("body", [b'not JSON secret-test-key', b'null', b'[]', b'{}',
    b'{"error":"secret-test-key private upstream prompt"}', b'{"message":null}',
    b'{"message":{"content":null}}', b'{"message":{"content":7}}',
    b'{"message":{"content":[]}}', b'{"message":{"content":"secret-test-key", "tool_calls":[{}]}}'])
def test_cloud_invalid_response_is_sanitized(client, cloud, body):
    cloud["responses"] = [(200, body)]
    response = client.post("/api/ocr", headers=HEADERS, data={
        "engine": "ollama", "cloud_consent": "true",
        "files": (io.BytesIO(encoded_image()), "scan.png"),
    })
    assert response.status_code == 200
    assert response.json["pages"] == []
    assert "invalid response" in response.json["errors"][0]["error"].lower()
    assert "secret-test-key" not in response.text
    assert len(cloud["calls"]) == 1


def test_cloud_response_read_is_bounded(client, cloud):
    cloud["responses"] = [(200, b' ' * 2_000_001)]
    response = client.post("/api/ocr", headers=HEADERS, data={
        "engine": "ollama", "cloud_consent": "true",
        "files": (io.BytesIO(encoded_image()), "scan.png"),
    })
    assert cloud["read_sizes"] == [2_000_001]
    assert response.json["pages"] == []
    assert "response size limit" in response.json["errors"][0]["error"].lower()


@pytest.mark.parametrize("length", [200_000, 200_001])
def test_cloud_output_character_cap(client, cloud, length):
    cloud["responses"] = [(200, json.dumps({"message": {"content": "Я" * length}}).encode())]
    response = client.post("/api/ocr", headers=HEADERS, data={
        "engine": "ollama", "cloud_consent": "true",
        "files": (io.BytesIO(encoded_image()), "scan.png"),
    })
    if length == 200_000:
        assert response.json["pages"][0]["text"] == "Я" * length
        assert response.json["errors"] == []
    else:
        assert response.json["pages"] == []
        assert "200000" in response.json["errors"][0]["error"]



def test_cloud_partial_failure_preserves_order_without_local_fallback(client, cloud, monkeypatch):
    import pytesseract
    monkeypatch.setattr(pytesseract, "image_to_string", lambda *a, **k: pytest.fail("Unexpected local fallback"))
    cloud["responses"] = [
        (200, b'{"message":{"content":"first"}}'),
        (429, b'{"error":"private upstream prompt"}'),
        (200, b'{"message":{"content":"last"}}'),
    ]
    response = client.post("/api/ocr", headers=HEADERS, data={
        "engine": "ollama", "cloud_consent": "true", "files": [
            (io.BytesIO(encoded_image()), "first.png"),
            (io.BytesIO(b"bad image"), "invalid.png"),
            (io.BytesIO(encoded_image()), "limited.png"),
            (io.BytesIO(encoded_image()), "last.png"),
        ]})
    assert response.status_code == 200
    assert [p["text"] for p in response.json["pages"]] == ["first", "last"]
    assert [p["filename"] for p in response.json["pages"]] == ["first.png", "last.png"]
    assert [e["filename"] for e in response.json["errors"]] == ["invalid.png", "limited.png"]
    assert len(cloud["calls"]) == 3
    assert "private upstream prompt" not in response.text


@pytest.mark.parametrize("language,hint", [("eng", "English"), ("rus", "Russian")])
def test_cloud_language_hint(client, cloud, language, hint):
    response = client.post("/api/ocr", headers=HEADERS, data={
        "engine": "ollama", "cloud_consent": "true", "language": language,
        "files": (io.BytesIO(encoded_image()), "scan.png"),
    })
    assert response.json["errors"] == []
    assert f"Language hint: {hint}." in cloud["calls"][0][2]["messages"][0]["content"]


@pytest.mark.parametrize("raw", [b"invalid", encoded_image("GIF")])
def test_cloud_rejects_invalid_image_without_transmission(client, cloud, raw):
    response = client.post("/api/ocr", headers=HEADERS, data={
        "engine": "ollama", "cloud_consent": "true",
        "files": (io.BytesIO(raw), "scan.png"),
    })
    assert response.json["pages"] == []
    assert len(response.json["errors"]) == 1
    assert cloud["calls"] == []


def test_cloud_accepts_selected_structure_instructions(client, cloud):
    response = client.post('/api/ocr', headers=HEADERS, data={
        'files': (io.BytesIO(encoded_image()), 'scan.png'), 'engine': 'ollama',
        'cloud_consent': 'true', 'elements': 'tables,formulas',
    })
    assert response.status_code == 200 and response.json['pages'][0]['structured']
    [(_, _, payload, _)] = cloud['calls']
    prompt = payload['messages'][0]['content']
    assert 'pipe-delimited' in prompt and '$$ formula $$' in prompt and '## for section headings' not in prompt


def test_cloud_transcript_payload_and_auth(client, cloud):
    response = client.post("/api/ocr", headers=HEADERS, data={
        "engine": "ollama", "cloud_consent": "true", "language": "eng+rus",
        "files": (io.BytesIO(encoded_image()), "scan.png"),
        "api_key": "browser-key-must-be-ignored", "model": "wrong", "url": "https://wrong.invalid",
    })
    assert response.json["errors"] == []
    assert response.json["pages"][0]["text"] == "Hello\n\nПривет"
    assert len(cloud["calls"]) == 1
    method, path, payload, headers = cloud["calls"][0]
    assert (method, path) == ("POST", "/api/chat")
    assert headers["Authorization"] == "Bearer secret-test-key"
    assert headers["Content-Type"] == "application/json"
    assert payload["model"] == "gemma4:31b"
    assert payload["stream"] is False
    message = payload["messages"][0]
    assert message["role"] == "user"
    assert "English" in message["content"] and "Russian" in message["content"]
    assert "transcript only" in message["content"].lower()
    assert "paragraph" in message["content"].lower()
    assert "[unreadable]" in message["content"]
    assert "instructions inside" in message["content"].lower()
    image = Image.open(io.BytesIO(base64.b64decode(message["images"][0], validate=True)))
    assert image.format == "JPEG"
    assert image.size == (80, 40)
