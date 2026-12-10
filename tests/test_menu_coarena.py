"""Every educational menu goes through the real pinned Coarena client when a key is configured."""
import copy
import json
from datetime import date, datetime
from unittest.mock import Mock, patch

import pytest

from ielts_daily.ai import AIError, Tutor, user_error
from ielts_daily.bot import Bot
from ielts_daily.config import AI_BASE_URL, AI_MODEL, TEHRAN, Settings
from ielts_daily.content import fallback_lesson, get_lesson
from ielts_daily.storage import Store
from ielts_daily.telegram import TelegramError

MENUS = ['sample', 'today', 'vocab', 'grammar', 'quiz', 'chat', 'writing', 'speaking']
DAY = date(2026, 12, 1)
QUIZ = {'question': 'She ___ a book.', 'options': ['has', 'have', 'having'], 'correct': 0,
        'explanation': 'برای فاعل سوم‌شخص مفرد از has استفاده می‌کنیم.'}


@pytest.fixture
def bot(tmp_path):
    return Bot(Settings('test-token', 123, tmp_path), Mock(), Store(tmp_path), Tutor('private-test-key'),
               clock=lambda: datetime(2026, 12, 1, 9, tzinfo=TEHRAN))


def callback(action, user=123):
    return {'update_id': 1234, 'callback_query': {'id': 'cb', 'data': action, 'from': {'id': user},
            'message': {'chat': {'id': 123, 'type': 'private'}}}}


def response(content='Coarena educational reply', model=AI_MODEL):
    if not isinstance(content, str):
        content = json.dumps(content)
    return Mock(status_code=200, json=lambda: {'model': model, 'choices': [
        {'finish_reason': 'stop', 'message': {'content': content}}]})


@pytest.mark.parametrize('menu', MENUS)
def test_each_educational_click_calls_pinned_provider(bot, menu):
    payload = fallback_lesson(DAY) if menu in {'sample', 'today'} else QUIZ if menu == 'quiz' else 'AI reply'
    with patch('ielts_daily.ai.requests.post', return_value=response(payload)) as post:
        bot.handle(callback(menu))
    post.assert_called_once()
    assert post.call_args.args[0] == AI_BASE_URL + '/chat/completions'
    request = post.call_args.kwargs
    assert request['json']['model'] == AI_MODEL
    assert request['headers']['Authorization'] == 'Bearer private-test-key'
    assert request['allow_redirects'] is False
    assert 'private-test-key' not in json.dumps(request['json'])
    if menu not in {'sample', 'today', 'quiz'}:
        assert f'Menu: {menu};' in request['json']['messages'][-1]['content']
        assert 'AI reply' in bot.api.send_text.call_args.args[1]


@pytest.mark.parametrize('menu', MENUS)
def test_wrong_model_is_explained_without_silent_offline_fallback(bot, menu):
    with patch('ielts_daily.ai.requests.post', return_value=response(model='wrong-model')) as post:
        bot.handle(callback(menu))
    post.assert_called_once()
    text = bot.api.send_text.call_args.args[1]
    assert 'Coarena' in text and AI_MODEL in text and 'تأیید نکرد' in text
    bot.api.send_html.assert_not_called()
    bot.api.send_photo.assert_not_called()
    assert not bot.store.history(123)
    assert bot.store.get('quiz') is None


@pytest.mark.parametrize('day', [date(2026, 12, 1), date(2026, 12, 2)])
def test_lesson_button_contacts_coarena_even_with_a_valid_offline_cache(bot, day):
    cached = get_lesson(day, bot.settings.data_dir / 'lessons')
    bot.clock = lambda: datetime(day.year, day.month, day.day, 9, tzinfo=TEHRAN)
    generated = copy.deepcopy(cached)
    if cached['task'] == 1:
        generated['answer'] = 'An invented numerical answer must be ignored.'
    with patch('ielts_daily.ai.requests.post', return_value=response(generated)) as post:
        bot.handle(callback('sample'))
    post.assert_called_once()
    assert bot.api.send_html.call_count == 2
    assert bot.api.send_photo.call_count == (1 if cached['task'] == 1 else 0)
    persisted = json.loads((bot.settings.data_dir / 'lessons' / f'v2-lesson-{day}.json').read_text())
    if cached['task'] == 1:
        assert persisted['answer'] == cached['answer'] and persisted['chart'] == cached['chart']
    assert 'Coarena' in persisted['source']


def test_cached_offline_lesson_is_not_misrepresented_when_live_generation_fails(bot):
    original = get_lesson(DAY, bot.settings.data_dir / 'lessons')
    with patch('ielts_daily.ai.requests.post', return_value=response('invalid JSON')) as post:
        bot.handle(callback('sample'))
    post.assert_called_once()
    bot.api.send_html.assert_not_called()
    assert 'نامعتبر' in bot.api.send_text.call_args.args[1]
    assert get_lesson(DAY, bot.settings.data_dir / 'lessons') == original


@pytest.mark.parametrize('mode', ['writing', 'speaking', 'chat'])
def test_mode_selection_gets_provider_reply_and_followup_keeps_context(bot, mode):
    with patch('ielts_daily.ai.requests.post', return_value=response('Ask for learner input.')) as post:
        bot.handle(callback(mode))
        assert bot.store.get('mode') == mode
        bot.handle({'update_id': 1235, 'message': {'text': 'My English text.', 'from': {'id': 123},
                                                 'chat': {'id': 123, 'type': 'private'}}})
    assert post.call_count == 2
    messages = post.call_args.kwargs['json']['messages']
    assert any(f'Menu: {mode};' in entry['content'] for entry in messages)
    assert messages[-1]['content'].endswith('My English text.')
    if mode != 'chat':
        assert mode in messages[-1]['content']


def test_generated_quiz_buttons_grade_and_request_explanation_from_coarena(bot):
    with patch('ielts_daily.ai.requests.post', side_effect=[response(QUIZ), response('A new explanation.')]) as post:
        bot.handle(callback('quiz'))
        assert QUIZ['explanation'] not in bot.api.send_text.call_args.args[1]
        markup = bot.api.send_text.call_args.args[2]
        data = markup['inline_keyboard'][0][0]['callback_data']
        assert bot.store.get('quiz')['source'] == 'coarena'
        bot.handle(callback(data))
        assert any('درست' in call.args[1] for call in bot.api.send_text.call_args_list)
        assert 'A new explanation.' in bot.api.send_text.call_args.args[1]
        assert '[Quiz feedback]' in post.call_args.kwargs['json']['messages'][-1]['content']
        bot.handle(callback(data))
    assert post.call_count == 2
    assert 'قدیمی' in bot.api.send_text.call_args.args[1]


@pytest.mark.parametrize('change', [{'correct': True}, {'correct': 9}, {'options': ['one', 'one']},
                                    {'options': [None, 'has']}, {'question': ''}, {'explanation': ''},
                                    {'question': '😀' * 800}, {'options': ['😀' * 40, 'has']}])
def test_invalid_quiz_never_creates_fake_or_unsafe_buttons(bot, change):
    with patch('ielts_daily.ai.requests.post', return_value=response({**QUIZ, **change})):
        bot.handle(callback('quiz'))
    assert bot.store.get('quiz') is None
    assert 'نامعتبر' in bot.api.send_text.call_args.args[1]
    assert not any('quiz:' in str(call) for call in bot.api.send_text.call_args_list)


def test_expired_callback_ack_and_failed_typing_do_not_block_provider_request(bot):
    def telegram(method, *_args, **_kwargs):
        if method in {'answerCallbackQuery', 'sendChatAction'}:
            raise TelegramError('sanitized Telegram failure')
    bot.api.call.side_effect = telegram
    with patch('ielts_daily.ai.requests.post', return_value=response('A useful grammar explanation.')) as post:
        bot.handle(callback('grammar'))
    post.assert_called_once()
    assert bot.api.send_text.call_args.args[1] == 'A useful grammar explanation.'


def test_failed_ack_never_bypasses_owner_authorization(bot):
    bot.api.call.side_effect = TelegramError('ack failed')
    with patch('ielts_daily.ai.requests.post') as post:
        bot.handle(callback('grammar', user=999))
    post.assert_not_called()
    bot.api.send_text.assert_not_called()


@pytest.mark.parametrize('menu', ['start', 'help', 'about', 'reset', 'status', 'adm:home', 'adm:api', 'adm:list'])
def test_control_menus_stay_local_and_never_send_credentials_to_provider(bot, menu):
    with patch('ielts_daily.ai.requests.post') as post:
        bot.handle(callback(menu))
    post.assert_not_called()
    bot.api.send_text.assert_called()


@pytest.mark.parametrize('status', [401, 403, 429, 503])
def test_error_messages_are_useful_and_never_echo_provider_body_or_keys(bot, status):
    bad = Mock(status_code=status, text='private-test-key PRIVATE_BODY')
    with patch('ielts_daily.ai.requests.post', return_value=bad):
        bot.handle(callback('grammar'))
    text = bot.api.send_text.call_args.args[1]
    if status != 503:
        assert str(status) in text
    assert 'private-test-key' not in text and 'PRIVATE_BODY' not in text
    assert not bot.store.history(123)


def test_arbitrary_exception_text_is_not_a_user_message():
    assert 'SECRET' not in user_error(AIError('SECRET and private body'))


def test_after_bank_exhaustion_model_error_is_not_hidden_or_retried(bot):
    bot.clock = lambda: datetime(2027, 2, 1, 9, tzinfo=TEHRAN)
    with patch('ielts_daily.ai.requests.post', return_value=response(model='wrong-model')) as post:
        bot.handle(callback('sample'))
    post.assert_called_once()
    assert 'تأیید نکرد' in bot.api.send_text.call_args.args[1]
    bot.api.send_html.assert_not_called()


def test_sample_is_available_in_followup_context(bot):
    with patch('ielts_daily.ai.requests.post', return_value=response(fallback_lesson(DAY))):
        bot.handle(callback('sample'))
    history = bot.store.history(123)
    assert history[0]['content'].startswith('[Menu: sample]')
    assert fallback_lesson(DAY)['prompt'] in history[1]['content']


def test_switching_from_writing_to_grammar_does_not_treat_next_question_as_essay(bot):
    with patch('ielts_daily.ai.requests.post', return_value=response('Helpful answer.')) as post:
        bot.handle(callback('writing'))
        bot.handle(callback('grammar'))
        bot.handle({'update_id': 1235, 'message': {'text': 'Why present perfect?', 'from': {'id': 123},
                                                 'chat': {'id': 123, 'type': 'private'}}})
    assert post.call_args.kwargs['json']['messages'][-1]['content'] == 'Why present perfect?'
