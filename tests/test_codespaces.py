import json
from pathlib import Path
from unittest.mock import patch

import pytest

from workspace import codespaces


@pytest.fixture
def env():
    return {"CODESPACE_NAME": "friendly-bot-abc123", "GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN": "app.github.dev"}


def test_prepare_builds_https_url_and_keeps_secrets_private(tmp_path, env, capsys):
    values, url = codespaces.prepare(tmp_path, {**env, "BOT_TOKEN": "private-bot-key", "COARENA_API_KEY": "private-ai-key"})
    assert url == "https://friendly-bot-abc123-5678.app.github.dev"
    assert values["N8N_SECURE_COOKIE"] == "true"
    assert values["BOT_TOKEN"] == "private-bot-key"
    assert values["COARENA_API_KEY"] == "private-ai-key"
    assert (tmp_path / ".env").stat().st_mode & 0o777 == 0o600
    assert "private-bot-key" not in capsys.readouterr().out
    again, _ = codespaces.prepare(tmp_path, env)
    assert again["POSTGRES_PASSWORD"] == values["POSTGRES_PASSWORD"]
    assert again["N8N_ENCRYPTION_KEY"] == values["N8N_ENCRYPTION_KEY"]
    assert again["BOT_TOKEN"] == "private-bot-key"


def test_incomplete_secrets_not_overwritten(tmp_path, env):
    (tmp_path / ".env").write_text("existing")
    with pytest.raises(ValueError, match="Incomplete"):
        codespaces.prepare(tmp_path, env)
    assert (tmp_path / ".env").read_text() == "existing"


@pytest.mark.parametrize("updates", [{"CODESPACE_NAME": ""}, {"CODESPACE_NAME": "x/evil"},
                                      {"GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN": "x\nother"}])
def test_invalid_forwarding_hostname_rejected(tmp_path, env, updates):
    with pytest.raises(ValueError, match="hostname"):
        codespaces.prepare(tmp_path, {**env, **updates})


def test_editor_starts_without_bot_credentials_and_does_not_start_bridge(tmp_path, env, monkeypatch):
    monkeypatch.setattr(codespaces, "WORKSPACE", tmp_path)
    with patch.dict("os.environ", env, clear=True), patch("workspace.codespaces.preflight"), \
            patch("workspace.codespaces.subprocess.run") as run:
        codespaces.main(["start"])
    command = run.call_args.args[0]
    assert command[-4:] == ["up", "-d", "postgres", "n8n"]
    assert "bot-api" not in command and "listener" not in command
    assert run.call_args.kwargs["env"]["BOT_TOKEN"] == "editor-only-not-a-bot-token"
    assert "editor-only" not in (tmp_path / ".env").read_text()


def test_connect_never_uses_placeholder_bot_token(tmp_path, env, monkeypatch):
    monkeypatch.setattr(codespaces, "WORKSPACE", tmp_path)
    with patch.dict("os.environ", env, clear=True), patch("workspace.codespaces.preflight"), \
            patch("workspace.codespaces.subprocess.run") as run:
        with pytest.raises(ValueError, match="BOT_TOKEN"):
            codespaces.main(["connect"])
    run.assert_not_called()


def test_connect_starts_only_bridge_when_secrets_available(tmp_path, env, monkeypatch):
    monkeypatch.setattr(codespaces, "WORKSPACE", tmp_path)
    with patch.dict("os.environ", {**env, "BOT_TOKEN": "private-test-value"}, clear=True), \
            patch("workspace.codespaces.preflight"), patch("workspace.codespaces.subprocess.run") as run:
        codespaces.main(["connect"])
    assert run.call_args.args[0][-4:] == ["up", "-d", "--build", "bot-api"]
    assert run.call_args.kwargs["env"]["BOT_TOKEN"] == "private-test-value"


def test_devcontainer_opens_only_n8n_and_sets_startup():
    config = json.loads(Path(".devcontainer/devcontainer.json").read_text())
    assert config["forwardPorts"] == [5678]
    assert "workspace/native.py install" in config["postStartCommand"]
    assert config["features"]["ghcr.io/devcontainers/features/node:1"]["version"] == "22"
    assert config["portsAttributes"]["5678"]["protocol"] == "http"


def test_missing_docker_gives_actionable_error_without_creating_secrets(tmp_path, monkeypatch):
    monkeypatch.setattr(codespaces, "WORKSPACE", tmp_path)
    with patch("workspace.codespaces.shutil.which", return_value=None):
        with pytest.raises(codespaces.WorkspaceError, match="Rebuild Container"):
            codespaces.main(["start"])
    assert not (tmp_path / ".env").exists()


@pytest.mark.parametrize("codes,message", [([1], "Compose v2"), ([0, 1], "engine is not reachable")])
def test_docker_failure_diagnostics_are_distinct_and_sanitized(codes, message):
    from subprocess import CompletedProcess
    results = [CompletedProcess([], code, stdout="PRIVATE_KEY", stderr="PRIVATE_KEY") for code in codes]
    with patch("workspace.codespaces.shutil.which", return_value="/usr/bin/docker"), \
            patch("workspace.codespaces.subprocess.run", side_effect=results):
        with pytest.raises(codespaces.WorkspaceError, match=message) as error:
            codespaces.preflight()
    assert "PRIVATE_KEY" not in str(error.value)


def test_preflight_missing_compose_file(tmp_path, monkeypatch):
    from subprocess import CompletedProcess
    monkeypatch.setattr(codespaces, "WORKSPACE", tmp_path)
    with patch("workspace.codespaces.shutil.which", return_value="/usr/bin/docker"), \
            patch("workspace.codespaces.subprocess.run", return_value=CompletedProcess([], 0)):
        with pytest.raises(codespaces.WorkspaceError, match="compose.yaml"):
            codespaces.preflight()


def test_doctor_does_not_create_or_print_private_configuration(tmp_path, env, monkeypatch, capsys):
    monkeypatch.setattr(codespaces, "WORKSPACE", tmp_path)
    with patch.dict("os.environ", {**env, "COARENA_API_KEY": "PRIVATE_KEY"}, clear=True), \
            patch("workspace.codespaces.preflight"):
        codespaces.main(["doctor"])
    output = capsys.readouterr().out
    assert "PASS" in output and "PRIVATE_KEY" not in output
    assert not (tmp_path / ".env").exists()
