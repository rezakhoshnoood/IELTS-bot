from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, patch

import pytest
import requests

from ielts_daily.ai import AIError, Tutor
from ielts_daily.config import AI_MODEL, Settings
from ielts_daily.storage import Store
from ielts_daily.telegram import Telegram, TelegramError, split_text


def test_split_preserves_text_and_utf16_limits():
    text = ("Hello رضا 🧩\n" * 1000) + "end"
    parts = split_text(text)
    assert "".join(parts) == text
    assert all(len(p.encode("utf-16-le")) // 2 <= 3900 for p in parts)


def test_transport_no_secret_in_network_error():
    session = Mock()
    session.post.side_effect = requests.ConnectionError("https://api.telegram.org/botPRIVATE_TOKEN/sendMessage")
    with pytest.raises(TelegramError) as error:
        Telegram("PRIVATE_TOKEN", session).send_text(123, "hi")
    assert "PRIVATE_TOKEN" not in str(error.value)
    assert session.post.call_count == 1


def test_429_is_retried():
    session = Mock()
    session.post.side_effect = [Mock(json=lambda: {"ok": False, "error_code": 429,
                                                  "parameters": {"retry_after": 1}}),
                                Mock(json=lambda: {"ok": True, "result": {"message_id": 1}})]
    with patch("ielts_daily.telegram.time.sleep") as sleep:
        result = Telegram("test", session).call("sendMessage", {"text": "hi"})
    sleep.assert_called_once_with(1)
    assert result["message_id"] == 1


def test_api_errors_are_sanitized():
    session = Mock()
    session.post.return_value.json.return_value = {"ok": False, "error_code": 401, "description": "secret"}
    with pytest.raises(TelegramError, match="401") as error:
        Telegram("TOKEN", session).call("getMe")
    assert "secret" not in str(error.value)


def test_config_requires_env(monkeypatch):
    monkeypatch.delenv("BOT_TOKEN", raising=False)
    monkeypatch.delenv("CHAT_ID", raising=False)
    with pytest.raises(ValueError, match="BOT_TOKEN"):
        Settings.load()
    monkeypatch.setenv("BOT_TOKEN", "test")
    monkeypatch.setenv("CHAT_ID", "not-a-number")
    with pytest.raises(ValueError, match="positive numeric"):
        Settings.load()
    monkeypatch.setenv("CHAT_ID", "123")
    assert Settings.load().chat_id == 123
    monkeypatch.setenv("DAILY_DELIVERY_MODE", "invalid")
    with pytest.raises(ValueError, match="DAILY_DELIVERY_MODE"):
        Settings.load()


def test_history_bounded_and_expired_entries_pruned(tmp_path):
    store = Store(tmp_path)
    for i in range(30):
        store.remember(123, "user", str(i))
    assert len(store.history(123)) == 12
    old = (datetime.now(timezone.utc) - timedelta(days=31)).isoformat()
    store.db.execute("UPDATE history SET created=?", (old,))
    store.db.commit()
    store.prune()
    assert store.history(123) == []


def test_ai_timeout_is_sanitized():
    with patch("ielts_daily.ai.requests.post", side_effect=requests.Timeout("API_KEY")):
        with pytest.raises(AIError) as error:
            Tutor("API_KEY").reply([], "Hello")
    assert "API_KEY" not in str(error.value)


def test_ai_request_contains_persian_tutor_policy():
    response = Mock(status_code=200)
    response.json.return_value = {"model": AI_MODEL, "choices": [
        {"message": {"content": "پاسخ"}, "finish_reason": "stop"}]}
    with patch("ielts_daily.ai.requests.post", return_value=response) as post:
        assert Tutor("key").reply([], "why") == "پاسخ"
    assert "Persian" in post.call_args.kwargs["json"]["messages"][0]["content"]


def test_send_html_uses_html_parse_mode_without_splitting():
    session = Mock()
    session.post.return_value.json.return_value = {"ok": True, "result": {"message_id": 5}}
    Telegram("test", session).send_html(123, "<b>Question</b>\nA &lt; B &amp; C")
    payload = session.post.call_args.kwargs["json"]
    assert payload["parse_mode"] == "HTML"
    assert payload["text"] == "<b>Question</b>\nA &lt; B &amp; C"
    assert session.post.call_count == 1


def test_send_html_rejects_oversize_before_network_call():
    session = Mock()
    with pytest.raises(ValueError, match="Telegram limit"):
        Telegram("test", session).send_html(123, "<b>" + "🧩" * 2000 + "</b>")
    session.post.assert_not_called()
