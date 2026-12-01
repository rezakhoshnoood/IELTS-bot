from datetime import datetime
from unittest.mock import Mock

import pytest

from ielts_daily.ai import AIError
from ielts_daily.bot import COMMANDS, Bot, keyboard
from ielts_daily.config import TEHRAN, Settings
from ielts_daily.storage import Store


@pytest.fixture
def app(tmp_path):
    settings = Settings("test-token", 123, tmp_path)
    api, store = Mock(), Store(tmp_path)
    return Bot(settings, api, store, clock=lambda: datetime(2026, 12, 1, 9, tzinfo=TEHRAN))


def message(text, chat=123, user=123, kind="private"):
    return {"update_id": 1, "message": {"chat": {"id": chat, "type": kind},
                                       "from": {"id": user}, "text": text}}


def callback(action, chat=123, user=123):
    return {"update_id": 2, "callback_query": {"id": "cb1", "data": action, "from": {"id": user},
            "message": {"chat": {"id": chat, "type": "private"}}}}


def test_start_has_all_buttons(app):
    app.handle(message("/start"))
    assert app.api.send_text.call_args.args[2] == keyboard()
    actions = {b["callback_data"] for row in keyboard()["inline_keyboard"] for b in row}
    assert {"sample", "vocab", "help", "about", "grammar", "quiz", "chat", "writing", "speaking"} <= actions


@pytest.mark.parametrize("update", [message("/start", chat=999), message("hello", user=999),
                                    message("/sample", kind="group"), callback("sample", user=999)])
def test_private_authorization(app, update):
    app.tutor = Mock()
    app.handle(update)
    app.api.send_text.assert_not_called()
    app.api.send_photo.assert_not_called()
    app.tutor.reply.assert_not_called()


def test_callback_is_acknowledged(app):
    app.handle(callback("grammar"))
    app.api.call.assert_any_call("answerCallbackQuery", {"callback_query_id": "cb1", "text": ""})
    assert "Present perfect" in app.api.send_text.call_args.args[1]


@pytest.mark.parametrize("command", ["help", "about", "grammar", "chat", "writing", "speaking", "status",
                                     "unknown", "menu", "reset"])
def test_commands_respond(app, command):
    app.handle(message("/" + command + "@TestBot"))
    app.api.send_text.assert_called()


def test_every_menu_button_is_routed(app):
    for row in keyboard()["inline_keyboard"]:
        for button in row:
            app.api.reset_mock()
            app.handle(callback(button["callback_data"]))
            app.api.send_text.assert_called()
    app.api.reset_mock()
    app.handle(message("/today"))
    app.api.send_photo.assert_not_called()
    assert app.api.send_html.call_count == 2


def test_quiz_checks_answer_and_rejects_old_button(app):
    app.handle(message("/quiz"))
    buttons = app.api.send_text.call_args.args[2]["inline_keyboard"]
    data = buttons[0][0]["callback_data"]
    app.handle(callback(data))
    assert "درست" in app.api.send_text.call_args.args[1]
    app.handle(callback(data))
    assert "قدیمی" in app.api.send_text.call_args.args[1]


def test_quiz_nonce_changes(app):
    app.ask_quiz()
    first = app.store.get("quiz")
    app.ask_quiz()
    assert app.store.get("quiz")["nonce"] != first["nonce"]


def test_no_key_fallback_does_not_fake_chat(app):
    app.handle(message("Why do we use have?"))
    assert "هنوز فعال نیست" in app.api.send_text.call_args.args[1]
    assert not app.store.history(123)


def test_tutor_receives_history_and_reset_deletes_it(app):
    app.tutor = Mock()
    app.tutor.reply.return_value = "Use has for he/she/it."
    app.handle(message("She have a book?"))
    assert len(app.store.history(123)) == 2
    app.handle(message("Why?"))
    history, question = app.tutor.reply.call_args.args
    assert len(history) == 2 and question == "Why?"
    app.handle(message("/reset"))
    assert app.store.history(123) == []


def test_ai_failure_is_graceful(app):
    app.tutor = Mock()
    app.tutor.reply.side_effect = AIError("unavailable")
    app.handle(message("Explain conditionals"))
    assert "فعلاً پاسخ نداد" in app.api.send_text.call_args.args[1]
    assert app.store.history(123) == []


def test_configure_registers_commands_and_menu(app):
    app.configure()
    methods = [call.args[0] for call in app.api.call.call_args_list]
    assert methods == ["setMyCommands", "setMyDescription", "setMyShortDescription", "setChatMenuButton"]
    assert {c for c, _ in COMMANDS} >= {"start", "sample", "vocab", "help", "about"}


def test_exhausted_topics_give_user_a_notice_instead_of_recycling(app):
    app.clock = lambda: datetime(2027, 2, 1, 9, tzinfo=TEHRAN)
    app.handle(message("/sample"))
    app.api.send_html.assert_not_called()
    assert "برای جلوگیری از تکرار" in app.api.send_text.call_args.args[1]


def test_task1_sample_button_sends_chart_and_two_messages(app):
    app.clock = lambda: datetime(2026, 12, 2, 9, tzinfo=TEHRAN)
    app.handle(callback("sample"))
    app.api.send_photo.assert_called_once()
    assert app.api.send_html.call_count == 2


def test_real_tutor_client_is_wired_to_coarena_for_telegram_chat(app):
    from unittest.mock import patch
    from ielts_daily.ai import Tutor
    from ielts_daily.config import AI_BASE_URL, AI_MODEL
    app.tutor = Tutor("private-test-key")
    response = Mock(status_code=200)
    response.json.return_value = {"model": AI_MODEL, "choices": [
        {"message": {"content": "درست: She has a book."}, "finish_reason": "stop"}]}
    with patch("ielts_daily.ai.requests.post", return_value=response) as post:
        app.handle(message("She have a book?"))
    assert post.call_args.args[0] == AI_BASE_URL + "/chat/completions"
    assert post.call_args.kwargs["json"]["model"] == AI_MODEL
    assert "She has a book" in app.api.send_text.call_args.args[1]
    assert len(app.store.history(123)) == 2
