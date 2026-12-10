import importlib.util
import json
import threading
from datetime import datetime
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from ielts_daily.config import Settings
from ielts_daily.workspace_api import Bridge, Server, handler_for


@pytest.fixture
def http_bridge():
    bridge = Mock()
    bridge.execute.return_value = {"ok": True}
    server = Server(("127.0.0.1", 0), handler_for(bridge, "x" * 48))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server.server_port, bridge
    server.shutdown()
    server.server_close()
    thread.join()


def request(port, path="/v1/status", body="{}", token="x" * 48, method="POST", content_type="application/json"):
    connection = HTTPConnection("127.0.0.1", port, timeout=5)
    connection.request(method, path, body=body, headers={"Authorization": "Bearer " + token,
                                                       "Content-Type": content_type})
    response = connection.getresponse()
    result = response.status, json.loads(response.read())
    connection.close()
    return result


def test_bridge_auth_required(http_bridge):
    port, bridge = http_bridge
    assert request(port, token="wrong")[0] == 401
    bridge.execute.assert_not_called()
    assert request(port) == (200, {"ok": True})


@pytest.mark.parametrize("kwargs,status", [({"path": "/v1/status?token=secret"}, 404),
                                            ({"body": "bad json"}, 400),
                                            ({"method": "GET"}, 405),
                                            ({"content_type": "text/plain"}, 415),
                                            ({"body": "a" * 2049}, 413)])
def test_bridge_rejects_bad_http_inputs(http_bridge, kwargs, status):
    port, bridge = http_bridge
    assert request(port, **kwargs)[0] == status
    bridge.execute.assert_not_called()


def test_bridge_suppresses_raw_failure_details(http_bridge):
    port, bridge = http_bridge
    bridge.execute.side_effect = RuntimeError("PRIVATE_TOKEN and user essay")
    status, body = request(port)
    assert status == 500
    assert "PRIVATE_TOKEN" not in json.dumps(body)


def test_weak_bridge_token_refused():
    with pytest.raises(ValueError):
        handler_for(Mock(), "short")


def test_status_does_not_return_secrets_or_claim_listener_health(tmp_path):
    bridge = Bridge(Settings("SECRET_BOT", 123, tmp_path, api_key="SECRET_AI"))
    result = bridge.execute("status", {})
    assert result["ai_key_configured"] is True
    assert result["listener_health"] == "not monitored by this API"
    assert "SECRET" not in json.dumps(result)


@pytest.mark.parametrize("action,payload", [("shell", {}), ("send", {"chat_id": 999}),
                                            ("send", {"force": True}), ("preview", {"model": "other"}),
                                            ("status", []), ("send", {"command": "cat .env"})])
def test_api_has_no_arbitrary_destination_command_or_model(tmp_path, action, payload):
    bridge = Bridge(Settings("test", 123, tmp_path))
    with pytest.raises(ValueError):
        bridge.execute(action, payload)


def test_preview_and_send_use_same_cached_lesson(tmp_path):
    bridge = Bridge(Settings("test", 123, tmp_path))
    # Actual date does not affect whether a known offline lesson can be previewed.
    result = bridge.execute("preview", {"date": "2026-12-01"})
    assert result["task"] == 2 and "<b>Question</b>" in result["sample_html"]
    assert not list(tmp_path.glob("charts/*"))


def test_send_has_checkpoints_and_returns_counts(tmp_path):
    bridge = Bridge(Settings("test", 123, tmp_path))
    with patch("ielts_daily.workspace_api.Telegram") as api, patch("ielts_daily.workspace_api.datetime") as clock:
        clock.now.return_value = datetime(2026, 12, 1, 10)
        result = bridge.execute("send", {})
        assert result["sent"] == 2
        result = bridge.execute("send", {})
        assert result["sent"] == 0 and result["skipped"] == 2
        assert api.return_value.send_html.call_count == 2


def test_setup_generates_private_files_and_refuses_overwrite(tmp_path, capsys):
    spec = importlib.util.spec_from_file_location("workspace_setup", "workspace/setup.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.setup(tmp_path)
    env = (tmp_path / ".env").read_text()
    secret = (tmp_path / "secrets/bridge_token").read_text().strip()
    assert len(secret) >= 48
    assert (tmp_path / ".env").stat().st_mode & 0o777 == 0o600
    assert (tmp_path / "secrets").stat().st_mode & 0o777 == 0o700
    assert "BOT_TOKEN=\n" in env and "COARENA_API_KEY=\n" in env
    assert secret not in capsys.readouterr().out
    with pytest.raises(FileExistsError):
        module.setup(tmp_path)
    assert (tmp_path / "secrets/bridge_token").read_text().strip() == secret


def test_workflows_import_inactive_with_no_credentials_embedded():
    files = list(Path("workspace/workflows").glob("*.json"))
    assert len(files) == 7
    for path in files:
        workflow = json.loads(path.read_text())
        assert workflow["active"] is False
        import uuid
        assert str(uuid.UUID(workflow["versionId"])) == workflow["versionId"]
        assert workflow["settings"]["timezone"] == "Asia/Tehran"
        for node in workflow["nodes"]:
            if node["type"] == "n8n-nodes-base.httpRequest":
                assert node["parameters"]["url"].startswith("http://bot-api:8080/v1/")
                assert node["parameters"]["genericAuthType"] == "httpHeaderAuth"
                assert "credentials" not in node
            if node["type"] == "n8n-nodes-base.scheduleTrigger":
                assert node["parameters"]["rule"]["interval"][0]["expression"] == "0 9 * * *"
