from unittest.mock import Mock, patch

import pytest
import requests

from ielts_daily.__main__ import main
from ielts_daily.ai import AIError, Tutor
from ielts_daily.config import AI_BASE_URL, AI_MODEL, AISettings, Settings


@pytest.fixture(autouse=True)
def clear_provider_environment(monkeypatch):
    for key in ("COARENA_API_KEY", "COARENA_BASE_URL", "COARENA_MODEL", "OPENAI_API_KEY", "OPENAI_MODEL"):
        monkeypatch.delenv(key, raising=False)


def response(content="OK", model=AI_MODEL, reason="stop"):
    return Mock(status_code=200, json=lambda: {"model": model, "choices": [
        {"message": {"content": content}, "finish_reason": reason}]})


def test_exact_endpoint_model_and_authorization():
    with patch("ielts_daily.ai.requests.post", return_value=response("جواب")) as post:
        assert Tutor(" private-test-key ").reply([], "Explain conditionals") == "جواب"
    assert post.call_args.args == (AI_BASE_URL + "/chat/completions",)
    kwargs = post.call_args.kwargs
    assert kwargs["headers"] == {"Authorization": "Bearer private-test-key"}
    assert kwargs["json"]["model"] == AI_MODEL
    assert kwargs["allow_redirects"] is False
    assert kwargs["timeout"] == (10, 100)
    assert "response_format" not in kwargs["json"]


def test_json_generation_uses_same_provider_and_model():
    with patch("ielts_daily.ai.requests.post", return_value=response('{"answer":"example"}')) as post:
        assert Tutor("key").complete([], json_mode=True) == {"answer": "example"}
    payload = post.call_args.kwargs["json"]
    assert payload["model"] == AI_MODEL
    assert payload["response_format"] == {"type": "json_object"}
    assert payload["max_tokens"] == 6000


@pytest.mark.parametrize("model", ["gpt-4o-mini", "another-model", "", AI_MODEL.upper()])
def test_alternate_models_rejected_before_network(model):
    with patch("ielts_daily.ai.requests.post") as post:
        with pytest.raises(ValueError, match="Only deepseek"):
            Tutor("key", model)
    post.assert_not_called()


@pytest.mark.parametrize("base", ["http://coarena.ai/api/v1", "https://api.openai.com/v1",
                                  "https://coarena.ai.evil.example/api/v1", "https://coarena.ai/api/v1?key=x"])
def test_alternate_endpoints_rejected_before_network(base):
    with patch("ielts_daily.ai.requests.post") as post:
        with pytest.raises(ValueError, match="HTTPS Coarena"):
            Tutor("key", base_url=base)
    post.assert_not_called()


def test_trailing_slash_does_not_double_api_path():
    with patch("ielts_daily.ai.requests.post", return_value=response()) as post:
        Tutor("key", base_url=AI_BASE_URL + "/").check()
    assert post.call_args.args[0] == AI_BASE_URL + "/chat/completions"


@pytest.mark.parametrize("model", [None, "gpt-4o-mini", "provider-fallback", "deepseek-v4"])
def test_provider_fallback_or_missing_model_rejected(model):
    with patch("ielts_daily.ai.requests.post", return_value=response(model=model)) as post:
        with pytest.raises(AIError, match="required model"):
            Tutor("key").reply([], "Hello")
    assert post.call_count == 1


@pytest.mark.parametrize("status", [301, 302, 401, 403, 404, 429, 500, 503])
def test_http_failure_never_falls_back_or_discloses_body(status):
    error_response = Mock(status_code=status, text="private-test-key with private learner text")
    with patch("ielts_daily.ai.requests.post", return_value=error_response) as post:
        with pytest.raises(AIError, match=f"HTTP {status}") as error:
            Tutor("private-test-key").reply([], "private learner text")
    assert "private-test-key" not in str(error.value)
    assert "private learner text" not in str(error.value)
    assert post.call_count == 1
    error_response.json.assert_not_called()


@pytest.mark.parametrize("reason", ["length", "content_filter", None])
def test_incomplete_answers_rejected(reason):
    with patch("ielts_daily.ai.requests.post", return_value=response(reason=reason)):
        with pytest.raises(AIError, match="incomplete"):
            Tutor("key").reply([], "Hello")


@pytest.mark.parametrize("body", [None, [], {}, {"model": AI_MODEL, "choices": []},
                                  {"model": AI_MODEL, "choices": [{"message": {"content": None}}]}])
def test_malformed_provider_responses_are_safe(body):
    with patch("ielts_daily.ai.requests.post", return_value=Mock(status_code=200, json=lambda: body)):
        with pytest.raises(AIError):
            Tutor("key").reply([], "Hello")


def test_invalid_json_mode_answer_is_rejected():
    with patch("ielts_daily.ai.requests.post", return_value=response("not json")):
        with pytest.raises(AIError, match="invalid"):
            Tutor("key").complete([], json_mode=True)


def test_network_error_does_not_leak_credentials_or_retry_other_model():
    with patch("ielts_daily.ai.requests.post", side_effect=requests.Timeout("Bearer PRIVATE_KEY")) as post:
        with pytest.raises(AIError) as error:
            Tutor("PRIVATE_KEY").check()
    assert "PRIVATE_KEY" not in str(error.value)
    assert post.call_count == 1


def test_old_openai_secret_is_not_sent_to_new_provider(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "old-provider-key")
    assert AISettings.load().api_key == ""
    monkeypatch.setenv("BOT_TOKEN", "telegram-test")
    monkeypatch.setenv("CHAT_ID", "123")
    assert Settings.load().api_key == ""


def test_settings_load_coarena_config_without_exposing_keys(monkeypatch):
    monkeypatch.setenv("COARENA_API_KEY", " private-coarena-key ")
    monkeypatch.setenv("BOT_TOKEN", "private-telegram-token")
    monkeypatch.setenv("CHAT_ID", "123")
    monkeypatch.setenv("COARENA_BASE_URL", AI_BASE_URL + "/")
    settings = Settings.load()
    assert settings.api_key == "private-coarena-key"
    assert settings.model == AI_MODEL and settings.base_url == AI_BASE_URL
    assert "private-coarena-key" not in repr(settings)
    assert "private-telegram-token" not in repr(settings)
    assert "private-coarena-key" not in repr(AISettings.load())


@pytest.mark.parametrize("field,value", [("COARENA_MODEL", "other"), ("COARENA_BASE_URL", "http://wrong")])
def test_settings_reject_unapproved_model_or_endpoint(monkeypatch, field, value):
    monkeypatch.setenv(field, value)
    with pytest.raises(ValueError):
        AISettings.load()


def test_check_ai_uses_one_small_request_without_telegram_or_history(monkeypatch, caplog, tmp_path):
    monkeypatch.setenv("COARENA_API_KEY", "private-coarena-key")
    monkeypatch.delenv("BOT_TOKEN", raising=False)
    monkeypatch.delenv("CHAT_ID", raising=False)
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "no-data"))
    with patch("ielts_daily.ai.requests.post", return_value=response("PRIVATE_GENERATED_CONTENT")) as post:
        with caplog.at_level("INFO"):
            main(["check-ai"])
    payload = post.call_args.kwargs["json"]
    assert payload["max_tokens"] == 128
    assert payload["messages"] == [{"role": "user", "content": "Reply with OK only."}]
    assert post.call_count == 1
    assert "connection succeeded" in caplog.text
    assert AI_MODEL in caplog.text
    assert "private-coarena-key" not in caplog.text and "PRIVATE_GENERATED_CONTENT" not in caplog.text
    assert not (tmp_path / "no-data").exists()


def test_check_ai_fails_clearly_without_key():
    with patch("ielts_daily.ai.requests.post") as post:
        with pytest.raises(ValueError, match="COARENA_API_KEY"):
            main(["check-ai"])
    post.assert_not_called()


def test_provider_health_failure_is_not_reported_as_success(monkeypatch, caplog):
    monkeypatch.setenv("COARENA_API_KEY", "key")
    with patch("ielts_daily.ai.requests.post", return_value=Mock(status_code=401)):
        with caplog.at_level("INFO"), pytest.raises(AIError):
            main(["check-ai"])
    assert "connection succeeded" not in caplog.text


def test_example_config_is_valid_and_uses_only_coarena():
    from pathlib import Path
    example = dict(line.split("=", 1) for line in Path(".env.example").read_text().splitlines()
                   if line and not line.startswith("#") and "=" in line)
    assert example["COARENA_MODEL"] == AI_MODEL
    assert example["COARENA_BASE_URL"] == AI_BASE_URL
    assert "OPENAI_API_KEY" not in example
    workflow = Path(".github/workflows/daily-ielts.yml").read_text()
    assert "secrets.COARENA_API_KEY" in workflow
    assert "secrets.OPENAI_API_KEY" not in workflow
    assert AI_MODEL in workflow


def test_workflow_reports_safe_failure_without_needing_downloaded_logs(monkeypatch, tmp_path, capsys):
    import textwrap
    from pathlib import Path

    workflow = Path('.github/workflows/coarena-ai-test.yml').read_text()
    block = textwrap.dedent(workflow.split('        run: |\n', 1)[1])
    script = block.split("python - <<'PYTHON'\n", 1)[1].rsplit('PYTHON', 1)[0]
    summary = tmp_path / 'summary.md'
    monkeypatch.setenv('GITHUB_STEP_SUMMARY', str(summary))
    with patch('ielts_daily.__main__.main', side_effect=AIError('Coarena request failed (HTTP 401)')):
        with pytest.raises(SystemExit) as error:
            exec(compile(script, '<coarena-workflow>', 'exec'), {})
    assert error.value.code == 1
    assert '::error title=Coarena connection check::' in capsys.readouterr().out
    assert 'HTTP 401' in summary.read_text()
