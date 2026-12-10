import json
import subprocess
from unittest.mock import patch

import pytest

from workspace import native


@pytest.mark.parametrize("version,valid", [("v22.22.3", True), ("v20.19.0", True), ("v24.1.0", True),
                                          ("v18.20.0", False), ("v20.18.0", False), ("v25.0.0", False)])
def test_native_checks_supported_node_versions(version, valid):
    with patch("workspace.native.shutil.which", return_value="binary"), patch(
            "workspace.native.subprocess.run", return_value=subprocess.CompletedProcess([], 0, stdout=version)):
        if valid:
            native.check_node()
        else:
            with pytest.raises(native.NativeError):
                native.check_node()


def test_native_missing_node_is_clear():
    with patch("workspace.native.shutil.which", return_value=None):
        with pytest.raises(native.NativeError, match="Node.js/npm are missing"):
            native.check_node()


def test_native_editor_environment_excludes_provider_credentials(tmp_path):
    with patch.dict("os.environ", {"BOT_TOKEN": "private-bot", "COARENA_API_KEY": "private-ai",
                                   "GITHUB_TOKEN": "private-github", "PATH": "/bin"}, clear=True):
        env = native.native_env({"WORKSPACE_URL": "https://example.app.github.dev",
                                 "N8N_ENCRYPTION_KEY": "required-editor-key"}, tmp_path)
    assert not any(secret in env.values() for secret in ("private-bot", "private-ai", "private-github"))
    assert env["DB_TYPE"] == "sqlite"
    assert env["N8N_SECURE_COOKIE"] == "true"
    assert env["N8N_ENCRYPTION_KEY"] == "required-editor-key"


def test_native_export_rewrites_only_internal_api_without_credentials(tmp_path):
    output = native.export_workflows(tmp_path)
    assert len(list(output.glob("*.json"))) == 7
    for file in output.glob("*.json"):
        workflow = json.loads(file.read_text())
        assert workflow["active"] is False
        for node in workflow["nodes"]:
            if node["type"] == "n8n-nodes-base.httpRequest":
                assert node["parameters"]["url"].startswith("http://127.0.0.1:8080/v1/")
                assert "credentials" not in node


def test_install_is_isolated_and_pinned_without_docker(tmp_path):
    with patch("workspace.native.check_node"), patch("workspace.native.subprocess.run") as run:
        native.install(tmp_path)
    command = run.call_args.args[0]
    assert command[:2] == ["npm", "install"]
    assert f"n8n@{native.N8N_VERSION}" in command
    assert "--prefix" in command and "-g" not in command
    assert "docker" not in command
