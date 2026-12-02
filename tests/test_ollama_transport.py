"""Offline request and failure contracts for the local Ollama provider."""

import json
import socket
import urllib.error
import urllib.request
from io import BytesIO

import pytest

from abl_demo.providers import OllamaProvider


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Transport tests must use a fake response, never the network")

    monkeypatch.setattr(urllib.request, "urlopen", forbidden)
    monkeypatch.setattr(socket, "socket", forbidden)
    monkeypatch.setattr(socket, "getaddrinfo", forbidden)


@pytest.mark.parametrize(
    "payload, expected",
    [
        pytest.param(
            {"response": "Fictional caf\u00e9 inventory\nready.", "done": True},
            "Fictional caf\u00e9 inventory\nready.",
            id="utf8-response",
        ),
        pytest.param({"done": True}, "", id="missing-response"),
    ],
)
def test_complete_sends_local_request_and_decodes_response(monkeypatch, payload, expected):
    monkeypatch.setenv("OLLAMA_MODEL", "fictional-env-model")
    response = BytesIO(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
    calls = []

    def urlopen(request, *, timeout):
        calls.append((request, timeout))
        return response

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)

    result = OllamaProvider(model="fictional-model").complete(
        "Review fictional stock.\nKeep quotes: \"sample\".",
        "Count caf\u00e9 items.\nReport totals.",
    )

    assert result == expected
    assert response.closed
    assert len(calls) == 1
    request, timeout = calls[0]
    assert request.full_url == "http://localhost:11434/api/generate"
    assert request.get_method() == "POST"
    assert request.get_header("Content-type") == "application/json"
    assert timeout == 60
    assert isinstance(request.data, bytes)
    body = json.loads(request.data.decode("utf-8"))
    assert body == {
        "model": "fictional-model",
        "system": "Review fictional stock.\nKeep quotes: \"sample\".",
        "prompt": "Count caf\u00e9 items.\nReport totals.",
        "stream": False,
    }
    assert body["stream"] is False


@pytest.mark.parametrize(
    "error",
    [
        pytest.param(OSError("synthetic connection refused"), id="os-error"),
        pytest.param(
            urllib.error.URLError("synthetic connection refused"), id="url-error"
        ),
        pytest.param(TimeoutError("synthetic timeout"), id="timeout"),
    ],
)
def test_complete_wraps_transport_failure_with_local_context(monkeypatch, error):
    def urlopen(request, *, timeout):
        raise error

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)

    with pytest.raises(RuntimeError) as caught:
        OllamaProvider(model="fictional-model").complete("Review stock.", "Count items.")

    assert str(caught.value) == (
        "ABL_DEMO_PROVIDER=ollama could not reach the Ollama daemon at "
        "http://localhost:11434 (model 'fictional-model'). Is it running?"
    )
    assert caught.value.__cause__ is error
