import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import httpx2
import pytest
from typesafe_sdk import RetryPolicy, TypeSafeClient

from tests.helpers import make_raw_response
from token_saver.classifiers import ClassifierError, FixtureStore, SystemOneClassifier


def make_client(handler) -> TypeSafeClient:
    return TypeSafeClient(
        api_key="test-key",
        base_url="http://localhost:11434",
        transport=httpx2.MockTransport(handler),
        retry=RetryPolicy(max_retries=0),
        compression=False,
    )


def answer(request: httpx2.Request) -> httpx2.Response:
    return httpx2.Response(200, json=make_raw_response(task_type="rewrite", model="clef-flash"))


def test_results_carry_the_models_own_name(tmp_path):
    store = FixtureStore(tmp_path / "clef.json")
    classifier = SystemOneClassifier(make_client(answer), model="clef-flash", store=store)
    first = classifier.classify("Summarize this paragraph")
    assert (first.source, first.model, first.task_type) == ("clef-flash", "clef-flash", "rewrite")
    assert classifier.classify("Summarize this paragraph").source == "clef-flash"  # from the store
    assert len(store) == 1


def test_errors_name_the_model_instead_of_jev():
    classifier = SystemOneClassifier(
        make_client(lambda request: httpx2.Response(500, json={"error": "boom"})),
        model="clef-flash",
    )
    with pytest.raises(ClassifierError, match="clef-flash request failed"):
        classifier.classify("hello there")


def test_server_and_model_come_from_the_environment(monkeypatch):
    monkeypatch.delenv("TYPESAFE_BASE_URL", raising=False)
    monkeypatch.delenv("TYPESAFE_DEFAULT_MODEL", raising=False)
    with pytest.raises(ClassifierError, match="TYPESAFE_DEFAULT_MODEL"):
        SystemOneClassifier(base_url="http://localhost:11434")
    with pytest.raises(ClassifierError, match="TYPESAFE_BASE_URL"):
        SystemOneClassifier(model="clef-flash")
    monkeypatch.setenv("TYPESAFE_BASE_URL", "http://localhost:11434")
    monkeypatch.setenv("TYPESAFE_DEFAULT_MODEL", "clef-flash")
    with SystemOneClassifier() as classifier:
        assert classifier.model == "clef-flash"


class LoopbackServer(HTTPServer):
    address_family = socket.AF_INET6


def test_a_real_key_never_reaches_the_local_server(monkeypatch):
    seen = {}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            seen["path"] = self.path
            seen["authorization"] = self.headers.get("Authorization")
            seen["body"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            data = json.dumps(make_raw_response(model="clef-flash")).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    try:
        server = LoopbackServer(("::1", 0), Handler)
    except OSError:
        pytest.skip("no IPv6 loopback on this machine")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("TYPESAFE_API_KEY", "a-real-secret")
    try:
        url = f"http://[::1]:{server.server_port}"
        with SystemOneClassifier(base_url=url, model="clef-flash") as classifier:
            assert classifier.classify("hi").model == "clef-flash"
    finally:
        server.shutdown()
        server.server_close()
    assert seen["path"] == "/v1/systemone"
    assert seen["body"]["model"] == "clef-flash"
    assert "a-real-secret" not in str(seen)
