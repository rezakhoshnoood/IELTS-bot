"""Exercise the real polling loop and both API clients offline, without user credentials."""
import itertools
import json
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

from ielts_daily.__main__ import listen
from ielts_daily.bot import Bot
from ielts_daily.config import AI_BASE_URL, AI_MODEL, TEHRAN, Settings
from ielts_daily.storage import Store
from ielts_daily.telegram import Telegram

NOW = datetime(2026, 12, 1, 9, tzinfo=TEHRAN)
KEY = 'offline-test-coarena-key-not-real'


def message(number, text):
    return {'update_id': number, 'message': {'message_id': number, 'chat': {'id': 123, 'type': 'private'},
                                            'from': {'id': 123}, 'text': text}}


def callback(number, data):
    return {'update_id': number, 'callback_query': {
        'id': f'cb{number}', 'from': {'id': 123}, 'data': data,
        'message': {'chat': {'id': 123, 'type': 'private'}}}}


class TelegramSession:
    """In-process Bot API responses, keeping the real Telegram.call/send_html code in the test."""

    def __init__(self, updates):
        self.updates, self.calls, self.message_id = updates, [], 100

    def post(self, url, **kwargs):
        assert url.startswith('https://api.telegram.org/bottest-token/')
        method = url.rsplit('/', 1)[1]
        payload = kwargs.get('json', {})
        self.calls.append((method, payload))
        if method == 'getWebhookInfo':
            result = {'url': ''}
        elif method == 'getUpdates':
            result, self.updates = self.updates, []
        elif method == 'sendMessage':
            self.message_id += 1
            result = {'message_id': self.message_id, 'chat': {'id': payload['chat_id']}}
        else:
            result = True
        return Mock(status_code=200, json=lambda: {'ok': True, 'result': result})


def run_listener(settings, store, session, loops, now):
    stop = Mock()
    stop.is_set.side_effect = [False] * loops + [True]
    # Advancing monotonic time exercises scheduled checks without sleeps or a background process.
    monotonic = itertools.count(0, 60)
    with patch('ielts_daily.__main__.threading.Event', return_value=stop), \
            patch('ielts_daily.__main__.signal.signal'), \
            patch('ielts_daily.__main__.time.monotonic', side_effect=lambda: next(monotonic)), \
            patch('ielts_daily.__main__.Bot',
                  side_effect=lambda *args: Bot(*args, clock=lambda: now)):
        listen(settings, Telegram('test-token', session), store, tutor=None)


def test_owner_configures_api_creates_task_approves_and_receives_scheduled_content(tmp_path):
    settings = Settings('test-token', 123, tmp_path, delivery_mode='actions')
    store = Store(tmp_path)
    updates = [
        message(1, '/admin'), callback(2, 'adm:keywarn'), callback(3, 'adm:key'), message(4, KEY),
        callback(5, 'adm:test'), message(6, '/newtask'), message(7, 'Morning vocabulary'),
        message(8, 'Teach fresh English phrases with Persian examples for {{date}} in two messages.'),
        message(9, '09:00 daily'), message(10, '2'), callback(11, 'adm:preview:1'),
        callback(12, 'adm:send:1'), callback(13, 'adm:on:1'),
    ]
    session = TelegramSession(updates)
    generation = itertools.count(1)

    def provider(url, **kwargs):
        assert url == AI_BASE_URL + '/chat/completions'
        assert kwargs['headers']['Authorization'] == 'Bearer ' + KEY
        assert kwargs['json']['model'] == AI_MODEL
        assert kwargs['allow_redirects'] is False
        if kwargs['json'].get('response_format'):
            content = json.dumps({'topic': f'Original lesson {next(generation)}', 'messages': [
                {'title': title, 'sections': [{'heading': 'Practice', 'text': 'Useful English & Persian.'}]}
                for title in ('Vocabulary', 'Examples')]})
        else:
            content = 'OK'
        return Mock(status_code=200, json=lambda: {'model': AI_MODEL, 'choices': [
            {'finish_reason': 'stop', 'message': {'content': content}}]})

    with patch('ielts_daily.ai.requests.post', side_effect=provider) as post:
        run_listener(settings, store, session, loops=2, now=NOW)
        assert post.call_count == 3  # API check, preview, scheduled generation; approval does not regenerate.
        assert store.get('offset') == 14
        assert store.get('coarena_key_encrypted')
        assert not store.history(123)
        assert KEY.encode() not in (tmp_path / 'bot.sqlite3').read_bytes()
        rows = store.db.execute('SELECT status,receipts FROM activity_runs ORDER BY id').fetchall()
        assert len(rows) == 2
        assert all(status == 'sent' and len(json.loads(receipts)) == 2 for status, receipts in rows)
        html = [payload['text'] for method, payload in session.calls
                if method == 'sendMessage' and payload.get('parse_mode') == 'HTML']
        assert len(html) == 6  # Two preview, two approved, two scheduled messages.
        assert html[:2] == html[2:4]
        assert ('deleteMessage', {'chat_id': 123, 'message_id': 4}) in session.calls
        assert KEY not in json.dumps(session.calls)
        # A restart loads the encrypted key and existing successful schedule checkpoint.
        restarted = Store(tmp_path)
        second_session = TelegramSession([])
        run_listener(settings, restarted, second_session, loops=1, now=NOW + timedelta(minutes=5))
        assert post.call_count == 3
        assert not any(method == 'sendMessage' for method, _ in second_session.calls)
