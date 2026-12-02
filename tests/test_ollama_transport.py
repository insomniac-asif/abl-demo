"""Offline request and failure contracts for the local Ollama provider."""

import json
import socket
import urllib.error
import urllib.request
from io import BytesIO
from unittest.mock import Mock

import pytest

from abl_demo.providers import OllamaProvider


@pytest.fixture(autouse=True)
def offline_urlopen(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Transport tests must use a fake response, never the network")

    # Tests configure this one fake; no test replaces the guarded entry point.
    urlopen = Mock(side_effect=forbidden)
    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(urllib.request.OpenerDirector, "open", forbidden)
    monkeypatch.setattr(socket, "socket", forbidden)
    monkeypatch.setattr(socket, "create_connection", forbidden)
    monkeypatch.setattr(socket, "getaddrinfo", forbidden)
    return urlopen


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
def test_complete_sends_local_request_and_decodes_response(
    monkeypatch, offline_urlopen, payload, expected
):
    # An explicitly injected model takes precedence over the environment default.
    monkeypatch.setenv("OLLAMA_MODEL", "fictional-env-model")
    response = BytesIO(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
    offline_urlopen.side_effect = None
    offline_urlopen.return_value = response

    result = OllamaProvider(model="fictional-model").complete(
        "Review fictional stock.\nKeep quotes: \"sample\".",
        "Count caf\u00e9 items.\nReport totals.",
    )

    assert result == expected
    # The completed request must release its response stream.
    assert response.closed
    offline_urlopen.assert_called_once()
    (request,), kwargs = offline_urlopen.call_args
    assert request.full_url == "http://localhost:11434/api/generate"
    assert request.get_method() == "POST"
    assert request.get_header("Content-type") == "application/json"
    assert kwargs == {"timeout": 60}
    assert isinstance(request.data, bytes)
    body = json.loads(request.data.decode("utf-8"))
    assert body == {
        "model": "fictional-model",
        "system": "Review fictional stock.\nKeep quotes: \"sample\".",
        "prompt": "Count caf\u00e9 items.\nReport totals.",
        "stream": False,
    }
    assert body["stream"] is False


@pytest.mark.parametrize("failure_at", ["open", "read"])
@pytest.mark.parametrize(
    "error_type",
    [
        pytest.param(OSError, id="os-error"),
        pytest.param(urllib.error.URLError, id="url-error"),
        pytest.param(TimeoutError, id="timeout"),
    ],
)
def test_complete_wraps_transport_failure_with_local_context(
    monkeypatch, offline_urlopen, error_type, failure_at
):
    error = error_type("synthetic transport failure")
    response = None
    if failure_at == "open":
        offline_urlopen.side_effect = error
    else:
        # A connection can succeed before reading the response fails.
        response = BytesIO()
        monkeypatch.setattr(response, "read", Mock(side_effect=error))
        offline_urlopen.side_effect = None
        offline_urlopen.return_value = response

    with pytest.raises(RuntimeError) as caught:
        OllamaProvider(model="fictional-model").complete("Review stock.", "Count items.")

    offline_urlopen.assert_called_once()
    assert str(caught.value) == (
        "ABL_DEMO_PROVIDER=ollama could not reach the Ollama daemon at "
        "http://localhost:11434 (model 'fictional-model'). Is it running?"
    )
    assert caught.value.__cause__ is error
    if response is not None:
        response.read.assert_called_once_with()
        assert response.closed
