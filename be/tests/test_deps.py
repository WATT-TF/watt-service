import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from watt_be.deps import check_ext_llm
from watt_be.settings import ExtLLMSettings


@pytest.fixture
def models_server():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            body = json.dumps({"data": [{"id": "served-model"}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/v1"
    server.shutdown()


def test_ext_llm_ok_when_model_served(models_server):
    assert check_ext_llm(ExtLLMSettings(models_server, "served-model", ""))["status"] == "ok"


def test_ext_llm_error_when_model_missing(models_server):
    result = check_ext_llm(ExtLLMSettings(models_server, "other-model", ""))
    assert result["status"] == "error" and result["detail"] == "서버에 모델이 없음"


def test_ext_llm_error_without_settings():
    assert check_ext_llm(ExtLLMSettings("", "", ""))["status"] == "error"
