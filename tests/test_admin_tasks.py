import json
import stat
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, patch

import pytest

from ielts_daily.ai import AIError
from ielts_daily.bot import Bot
from ielts_daily.config import AI_BASE_URL, AI_MODEL, TEHRAN, Settings
from ielts_daily.credentials import Credentials
from ielts_daily.storage import Store
from ielts_daily.task_manager import Tasks, render_draft, schedule_value
from ielts_daily.telegram import TelegramError

NOW = datetime(2026, 12, 1, 9, tzinfo=TEHRAN)  # Tuesday
SECRET = 'test-private-coarena-credential'
SPEC = {'name': 'Vocabulary', 'prompt': 'Teach five phrases with Persian explanations on {{date}}.',
        'schedule': '09:00 daily', 'count': 2}


def raw(topic='Polite requests'):
    return {'topic': topic, 'messages': [
        {'title': '<Lesson>', 'sections': [{'heading': 'Examples', 'text': 'A & B < C'}]},
        {'title': 'تمرین', 'sections': [{'heading': 'Answer key', 'text': 'Please could you help?'}]},
    ]}


def telegram_message(text, number=1, user=123, chat=123, kind='private', **fields):
    return {'update_id': number, 'message': {'message_id': number, 'chat': {'id': chat, 'type': kind},
                                           'from': {'id': user}, 'text': text, **fields}}


def callback(data, user=123, chat=123, kind='private'):
    return {'update_id': 99, 'callback_query': {'id': 'cb', 'from': {'id': user}, 'data': data,
            'message': {'chat': {'id': chat, 'type': kind}}}}


@pytest.fixture
def bot(tmp_path):
    app = Bot(Settings('test-token', 123, tmp_path), Mock(), Store(tmp_path), clock=lambda: NOW)
    app.api.send_html.return_value = {'message_id': 7, 'chat': {'id': 123}}
    return app


def create(bot, **overrides):
    return bot.admin.tasks.create({**SPEC, **overrides}, NOW - timedelta(days=1))


def tutor(bot):
    bot.tutor = Mock()
    bot.tutor.complete.return_value = raw()
    return bot.tutor


def test_panel_is_reachable_from_command_and_button(bot):
    bot.handle(telegram_message('/admin'))
    assert 'پنل مدیر' in bot.api.send_text.call_args.args[1]
    bot.handle(callback('adm:home'))
    assert 'پنل مدیر' in bot.api.send_text.call_args.args[1]


@pytest.mark.parametrize('update', [telegram_message('/newtask', user=999),
                                    telegram_message('/admin', kind='group'),
                                    callback('adm:new', chat=999), callback('adm:key', user=999),
                                    callback('adm:remove', kind='group')])
def test_admin_actions_cannot_be_used_by_other_accounts(bot, update):
    bot.handle(update)
    assert bot.store.get('admin_session') is None
    assert bot.admin.tasks.all() == []
    bot.api.send_text.assert_not_called()


def test_task_wizard_and_edits_survive_restart(bot):
    bot.handle(telegram_message('/newtask'))
    for index, value in enumerate(['My vocabulary', SPEC['prompt']], 2):
        bot.handle(telegram_message(value, index))
    restarted = Bot(bot.settings, bot.api, Store(bot.settings.data_dir), clock=lambda: NOW)
    for index, value in enumerate(['18:30 mon,wed,fri', '2'], 4):
        restarted.handle(telegram_message(value, index))
    task = restarted.admin.tasks.all()[0]
    assert task['name'] == 'My vocabulary'
    assert task['schedule'] == '18:30 mon,wed,fri'
    assert task['enabled'] is False
    assert restarted.store.get('admin_session') is None
    restarted.handle(callback(f'adm:edit:{task["id"]}:prompt'))
    restarted.handle(telegram_message('A brand new lesson with examples and practice.', 6))
    assert restarted.admin.tasks.get(task['id'])['prompt'].startswith('A brand new')
    assert not restarted.store.history(123)


def test_invalid_wizard_input_stays_in_wizard_and_cancel_restores_chat(bot):
    bot.handle(telegram_message('/newtask'))
    bot.handle(telegram_message(''))
    assert bot.store.get('admin_session')['field'] == 'name'
    bot.handle(telegram_message('/cancel'))
    assert bot.store.get('admin_session') is None


@pytest.mark.parametrize('text', ['25:00 daily', '9:00 daily', '09:60 daily', '* * * * *',
                                  '09:00 mon,mon', '09:00 monday', '09:00', '09:00 daily extra'])
def test_schedule_rejects_invalid_and_code_like_input(text):
    with pytest.raises(ValueError):
        schedule_value(text)


def test_key_requires_explicit_step_is_encrypted_and_deleted(bot):
    bot.handle(callback('adm:keywarn'))
    assert bot.store.get('admin_session') is None
    bot.handle(callback('adm:key'))
    with patch('ielts_daily.credentials.Tutor') as factory:
        bot.handle(telegram_message(SECRET, 50))
        factory.assert_called_once_with(SECRET, AI_MODEL, AI_BASE_URL)
    bot.api.call.assert_any_call('deleteMessage', {'chat_id': 123, 'message_id': 50})
    assert SECRET not in json.dumps(bot.store.get('coarena_key_encrypted'))
    assert SECRET.encode() not in (bot.settings.data_dir / 'bot.sqlite3').read_bytes()
    assert bot.store.history(123) == []
    assert bot.store.get('admin_session') is None
    assert stat.S_IMODE((bot.settings.data_dir / 'admin-vault.key').stat().st_mode) == 0o600
    assert stat.S_IMODE((bot.settings.data_dir / 'bot.sqlite3').stat().st_mode) == 0o600
    assert SECRET not in str(bot.api.send_text.call_args_list)


def test_secret_redelivery_after_restart_never_reaches_tutor(bot):
    bot.handle(callback('adm:key'))
    bot.handle(telegram_message(SECRET, 50))
    other = Bot(bot.settings, bot.api, Store(bot.settings.data_dir), clock=lambda: NOW)
    other.tutor = Mock()
    other.handle(telegram_message(SECRET, 50))
    other.tutor.reply.assert_not_called()
    assert not other.store.history(123)


def test_key_deletion_failure_is_visible_but_never_echoes_key(bot):
    bot.handle(callback('adm:key'))
    bot.api.call.side_effect = TelegramError('sanitized error')
    bot.handle(telegram_message(SECRET, 50))
    assert 'حذف پیام ممکن نشد' in bot.api.send_text.call_args.args[1]
    assert SECRET not in bot.api.send_text.call_args.args[1]
    assert bot.store.get('coarena_key_encrypted')


@pytest.mark.parametrize('forwarded', [False, True])
def test_expired_or_forwarded_key_is_not_saved_or_tutored(bot, forwarded):
    bot.handle(callback('adm:key'))
    if not forwarded:
        bot.clock = lambda: NOW + timedelta(minutes=16)
    fields = {'forward_origin': {'type': 'user'}} if forwarded else {}
    tutor(bot)
    bot.handle(telegram_message(SECRET, 50, **fields))
    assert not bot.store.get('coarena_key_encrypted')
    bot.tutor.reply.assert_not_called()


def test_vault_missing_or_wrong_key_fails_closed_and_removal_falls_back_to_env(bot):
    vault = bot.admin.credentials
    vault.save(SECRET)
    assert vault.tutor().key == SECRET
    (bot.settings.data_dir / 'admin-vault.key').unlink()
    with pytest.raises(ValueError):
        vault.tutor()
    with pytest.raises(ValueError):
        vault.save('another-test-private-credential')
    vault.remove()
    assert vault.tutor() is None
    settings = Settings('token', 123, bot.settings.data_dir, api_key='environment-private-key')
    assert Credentials(settings, bot.store).tutor().key == 'environment-private-key'


def test_api_test_never_echoes_provider_error_or_key(bot):
    t = tutor(bot)
    t.check.side_effect = AIError('untrusted body should never be printed')
    bot.handle(callback('adm:test'))
    assert 'untrusted' not in str(bot.api.send_text.call_args_list)
    assert 'عملیات کامل نشد' in bot.api.send_text.call_args.args[1]


def test_preview_is_durable_and_approval_sends_exact_content_once(bot):
    task_id = create(bot)
    ai = tutor(bot)
    bot.handle(callback(f'adm:preview:{task_id}'))
    button = bot.api.send_text.call_args.args[2]['inline_keyboard'][0][0]['callback_data']
    preview = [c.args[1] for c in bot.api.send_html.call_args_list]
    assert '&lt;Lesson&gt;' in preview[0]
    bot.api.reset_mock()
    bot.api.send_html.return_value = {'message_id': 8, 'chat': {'id': 123}}
    other = Bot(bot.settings, bot.api, Store(bot.settings.data_dir), tutor=ai, clock=lambda: NOW)
    other.handle(callback(button))
    assert [c.args[1] for c in bot.api.send_html.call_args_list] == preview
    assert ai.complete.call_count == 1
    bot.api.reset_mock()
    other.handle(callback(button))
    bot.api.send_html.assert_not_called()


@pytest.mark.parametrize('change', ['prompt', 'enabled', 'expired', 'deleted'])
def test_old_draft_is_not_sendable_after_changes_or_timeout(bot, change):
    task_id = create(bot)
    run_id = bot.admin.tasks.generate(task_id, tutor(bot), NOW)
    now = NOW
    if change == 'prompt':
        bot.admin.tasks.edit(task_id, 'prompt', 'Change the lesson to a new topic and a quiz.')
    elif change == 'enabled':
        bot.admin.tasks.edit(task_id, 'enabled', False)
    elif change == 'deleted':
        bot.admin.tasks.delete(task_id)
    else:
        now += timedelta(minutes=31)
    with pytest.raises(ValueError):
        bot.admin.tasks.send(run_id, bot.api, 123, now)
    bot.api.send_html.assert_not_called()


def test_partial_send_records_receipt_and_blocks_automatic_and_manual_retry(bot):
    task_id = create(bot)
    ai = tutor(bot)
    bot.admin.tasks.edit(task_id, 'enabled', True)
    bot.api.send_html.side_effect = [{'message_id': 7, 'chat': {'id': 123}}, TelegramError('network')]
    assert bot.admin.tasks.tick(ai, bot.api, 123, NOW) == 0
    assert bot.admin.tasks.latest(task_id) == 'uncertain'
    run_id = bot.store.db.execute('SELECT id FROM activity_runs').fetchone()[0]
    assert json.loads(bot.admin.tasks.run(run_id)['receipts']) == [7]
    bot.api.reset_mock()
    assert bot.admin.tasks.tick(ai, bot.api, 123, NOW + timedelta(minutes=1)) == 0
    bot.api.send_html.assert_not_called()
    assert ai.complete.call_count == 1
    with pytest.raises(ValueError):
        bot.admin.tasks.send(run_id, bot.api, 123, NOW)


def test_failed_generation_is_attempted_once_per_scheduled_date(bot):
    task_id = create(bot)
    ai = tutor(bot)
    ai.complete.side_effect = AIError('failure')
    bot.admin.tasks.edit(task_id, 'enabled', True)
    bot.admin.tasks.tick(ai, bot.api, 123, NOW)
    bot.admin.tasks.tick(ai, bot.api, 123, NOW + timedelta(minutes=1))
    assert ai.complete.call_count == 1
    bot.api.send_html.assert_not_called()
    assert bot.admin.tasks.latest(task_id) == 'failed'


def test_schedules_use_tehran_weekdays_and_restart_checkpoint(bot):
    task_id = create(bot, schedule='09:00 tue,thu')
    bot.admin.tasks.edit(task_id, 'enabled', True)
    ai = tutor(bot)
    assert bot.admin.tasks.tick(ai, bot.api, 123, NOW - timedelta(minutes=1)) == 0
    assert bot.admin.tasks.tick(ai, bot.api, 123, NOW.astimezone(timezone.utc)) == 1
    restarted = Tasks(Store(bot.settings.data_dir))
    assert restarted.tick(ai, bot.api, 123, NOW + timedelta(minutes=5)) == 0
    assert restarted.tick(ai, bot.api, 123, NOW + timedelta(days=1)) == 0  # Wednesday
    assert restarted.latest(task_id) == 'sent'
    assert ai.complete.call_count == 1


def test_new_after_slot_paused_tasks_and_missing_api_do_not_send(bot):
    task_id = bot.admin.tasks.create(SPEC, NOW + timedelta(minutes=1))
    bot.admin.tasks.edit(task_id, 'enabled', True)
    ai = tutor(bot)
    assert bot.admin.tasks.tick(ai, bot.api, 123, NOW + timedelta(minutes=5)) == 0
    assert bot.admin.tasks.tick(None, bot.api, 123, NOW + timedelta(days=1)) == 0
    bot.admin.tasks.edit(task_id, 'enabled', False)
    assert bot.admin.tasks.tick(ai, bot.api, 123, NOW + timedelta(days=1)) == 0
    ai.complete.assert_not_called()


def test_duplicate_schedule_claim_and_lost_process_are_fail_closed(bot):
    task_id = create(bot)
    ai = tutor(bot)
    run_id = bot.admin.tasks.generate(task_id, ai, NOW, scheduled=True)
    restarted = Tasks(Store(bot.settings.data_dir))
    assert restarted.generate(task_id, ai, NOW, scheduled=True) is None
    assert ai.complete.call_count == 1
    with bot.store.db:
        bot.store.db.execute("UPDATE activity_runs SET status='sending' WHERE id=?", (run_id,))
    with pytest.raises(ValueError):
        restarted.send(run_id, bot.api, 123, NOW)
    bot.api.send_html.assert_not_called()


def test_prompt_variables_and_recent_topics_are_passed_to_exact_tutor(bot):
    task_id = create(bot, prompt='Writing Task {{task}} for {{date}} with a separate analysis.')
    ai = tutor(bot)
    run_id = bot.admin.tasks.generate(task_id, ai, NOW)
    bot.admin.tasks.send(run_id, bot.api, 123, NOW)
    ai.complete.return_value = raw('Shopping politely')
    bot.admin.tasks.generate(task_id, ai, NOW + timedelta(days=1))
    messages = ai.complete.call_args.args[0]
    assert 'Task 1 for 2026-12-02' in messages[1]['content']
    assert 'Polite requests' in messages[1]['content']
    assert ai.complete.call_args.kwargs['json_mode'] is True


@pytest.mark.parametrize('mutate', [
    lambda r: r.update(messages=[]),
    lambda r: r['messages'][1]['sections'][0].update(text='x' * 5000),
    lambda r: r.update(topic='!!!'),
    lambda r: r['messages'][0].update(sections=None),
    lambda r: r['messages'][0].update(title=42),
])
def test_invalid_or_long_second_message_prevents_all_delivery(bot, mutate):
    task_id = create(bot)
    ai = tutor(bot)
    draft = raw()
    mutate(draft)
    ai.complete.return_value = draft
    with pytest.raises(ValueError):
        bot.admin.tasks.generate(task_id, ai, NOW)
    bot.api.send_html.assert_not_called()
    assert bot.admin.tasks.latest(task_id) == 'failed'


def test_duplicate_topic_and_html_escaping():
    with pytest.raises(ValueError):
        render_draft(raw('POLITE-requests!'), SPEC, '2026-12-01', ['Polite requests'])
    _, messages = render_draft(raw(), SPEC, '2026-12-01', [])
    assert '<b>&lt;Lesson&gt;</b>' in messages[0]
    assert 'A &amp; B &lt; C' in messages[0]


def test_prune_removes_generated_text_and_keeps_recent_topic_receipts(bot):
    task_id = create(bot)
    run_id = bot.admin.tasks.generate(task_id, tutor(bot), NOW)
    bot.admin.tasks.send(run_id, bot.api, 123, NOW)
    bot.admin.tasks.prune(NOW + timedelta(days=2))
    run = bot.admin.tasks.run(run_id)
    assert run['messages'] is None and run['topic'] == 'Polite requests'
    bot.admin.tasks.prune(NOW + timedelta(days=91))
    with pytest.raises(ValueError):
        bot.admin.tasks.run(run_id)


def test_legacy_daily_time_and_pause_only_affect_server_mode(bot):
    from ielts_daily.scheduler import tick
    bot.settings = Settings('test-token', 123, bot.settings.data_dir, delivery_mode='server')
    bot.handle(callback('adm:legacytime'))
    bot.handle(telegram_message('18:00', 10))
    assert bot.store.get('server_daily_time') == '18:00'
    with patch('ielts_daily.scheduler.get_lesson') as lesson, patch('ielts_daily.scheduler.send_lesson'):
        assert not tick(bot.settings, bot.api, bot.store, now=NOW)
        bot.handle(callback('adm:legacyoff'))
        assert not tick(bot.settings, bot.api, bot.store, now=NOW.replace(hour=18))
        lesson.assert_not_called()
        bot.handle(callback('adm:legacyon'))
        assert tick(bot.settings, bot.api, bot.store, now=NOW.replace(hour=18))
        assert not tick(bot.settings, bot.api, bot.store, now=NOW.replace(hour=19))


def test_listener_runs_custom_tasks_in_actions_mode_using_current_tutor(bot):
    from ielts_daily.__main__ import listen
    task_id = create(bot)
    bot.admin.tasks.edit(task_id, 'enabled', True)
    ai = tutor(bot)
    event = Mock()
    event.is_set.side_effect = [False, True]
    bot.api.call.side_effect = lambda method, *args, **kw: [] if method == 'getUpdates' else {}
    with patch('ielts_daily.__main__.threading.Event', return_value=event), \
            patch('ielts_daily.__main__.signal.signal'), \
            patch('ielts_daily.__main__.Bot', return_value=bot):
        # The listener's original tutor argument is deliberately absent/stale.
        listen(bot.settings, bot.api, bot.store, tutor=None)
    assert ai.complete.call_count == 1
    assert bot.admin.tasks.latest(task_id) == 'sent'
    assert bot.api.send_html.call_count == 2


def test_real_pinned_coarena_request_is_used_for_new_task(bot):
    from ielts_daily.ai import Tutor
    task_id = create(bot)
    response = Mock(status_code=200)
    response.json.return_value = {'model': AI_MODEL, 'choices': [
        {'finish_reason': 'stop', 'message': {'content': json.dumps(raw())}}]}
    with patch('ielts_daily.ai.requests.post', return_value=response) as post:
        bot.admin.tasks.generate(task_id, Tutor(SECRET), NOW)
    assert post.call_args.args[0] == AI_BASE_URL + '/chat/completions'
    assert post.call_args.kwargs['json']['model'] == AI_MODEL
    assert post.call_args.kwargs['allow_redirects'] is False
    assert SECRET not in json.dumps(post.call_args.kwargs['json'])


def test_wrong_provider_model_is_rejected_before_any_send(bot):
    from ielts_daily.ai import Tutor
    task_id = create(bot)
    response = Mock(status_code=200)
    response.json.return_value = {'model': 'unapproved-model', 'choices': [
        {'finish_reason': 'stop', 'message': {'content': json.dumps(raw())}}]}
    with patch('ielts_daily.ai.requests.post', return_value=response), pytest.raises(AIError):
        bot.admin.tasks.generate(task_id, Tutor(SECRET), NOW)
    bot.api.send_html.assert_not_called()


def test_stale_delete_button_cannot_delete_edited_task(bot):
    task_id = create(bot)
    bot.handle(callback(f'adm:delete:{task_id}'))
    button = bot.api.send_text.call_args.args[2]['inline_keyboard'][0][0]['callback_data']
    bot.admin.tasks.edit(task_id, 'name', 'A changed name')
    bot.handle(callback(button))
    assert bot.admin.tasks.get(task_id)['name'] == 'A changed name'
