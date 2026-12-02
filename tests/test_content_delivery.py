import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock

import pytest

from ielts_daily.ai import AIError
from ielts_daily.charts import make_chart
from ielts_daily.config import TEHRAN, Settings
from ielts_daily.content import (
    EPOCH,
    ContentUnavailable,
    _chart_answer,
    _unique,
    fallback_lesson,
    get_lesson,
    task_for,
    validate_lesson,
)
from ielts_daily.curriculum import ESSAY_TOPICS
from ielts_daily.delivery import send_lesson
from ielts_daily.formatting import plain_text, render_messages
from ielts_daily.scheduler import due, tick
from ielts_daily.storage import Store
from ielts_daily.telegram import TelegramError


@pytest.mark.parametrize("offset", range(48))
def test_every_offline_lesson_meets_all_constraints(offset):
    day = EPOCH + timedelta(days=offset)
    lesson = fallback_lesson(day)
    validate_lesson(lesson, day)
    assert lesson["task"] == (2 if offset % 2 == 0 else 1)
    assert len(lesson["vocabulary"]) == 10


def test_full_bank_does_not_repeat_topics_questions_or_answers(tmp_path):
    lessons = [get_lesson(EPOCH + timedelta(days=n), tmp_path) for n in range(48)]
    for field in ("topic", "prompt", "answer"):
        assert len({lesson[field] for lesson in lessons}) == 48
    history = json.loads((tmp_path / "topic-history-v2.json").read_text())
    assert len(history) == 48
    assert get_lesson(EPOCH, tmp_path) == lessons[0]
    assert len(json.loads((tmp_path / "topic-history-v2.json").read_text())) == 48


def test_calendar_alternation_across_month_and_year_boundaries():
    for n in range(1, 500):
        day = EPOCH + timedelta(days=n)
        assert task_for(day) != task_for(day - timedelta(days=1))
    with pytest.raises(ValueError):
        task_for(EPOCH - timedelta(days=1))


def test_chart_and_answer_share_every_number(tmp_path):
    day = date(2026, 12, 2)
    lesson = get_lesson(day, tmp_path)
    chart = lesson["chart"]
    assert lesson["answer"] == _chart_answer(chart)
    assert all(f"{value}%" in lesson["answer"] for key in ("old", "new") for value in chart[key])
    assert make_chart(chart, tmp_path / "chart.png").stat().st_size > 1000
    lesson["answer"] = lesson["answer"].replace(f"{chart['old'][0]}%", "999%", 1)
    with pytest.raises(ValueError, match="verified numerical template"):
        validate_lesson(lesson, day)


def test_two_separate_html_messages_with_question_and_answer_together():
    for n in (0, 1):
        lesson = fallback_lesson(EPOCH + timedelta(days=n))
        sample, analysis = render_messages(lesson)
        assert lesson["prompt"] in plain_text(sample)
        assert lesson["answer"] in plain_text(sample)
        assert "<b>Question</b>" in sample and "<b>Model answer" in sample
        assert "<b>Grammar</b>" in analysis and "<b>Vocabulary" in analysis
        assert lesson["answer"] not in plain_text(analysis)
        assert lesson["analysis"][0]["body"] not in plain_text(sample)
        assert all(len(plain_text(m).encode("utf-16-le")) // 2 <= 3900 for m in (sample, analysis))


def test_html_escape_all_untrusted_fields():
    lesson = fallback_lesson(EPOCH)
    lesson["prompt"] = 'Is A < B & C > D? <script>alert(1)</script>'
    lesson["analysis"][0]["body"] = '<b>not trusted</b> & "quoted"'
    sample, analysis = render_messages(lesson)
    assert "<script>" not in sample and "&lt;script&gt;" in sample
    assert '<b>not trusted</b>' not in analysis
    assert lesson["prompt"] in plain_text(sample)


def test_oversize_messages_are_rejected_not_split():
    lesson = fallback_lesson(EPOCH)
    lesson["analysis"][0]["body"] = "Long paragraph " * 500
    with pytest.raises(ValueError, match="Telegram limit"):
        render_messages(lesson)


@pytest.mark.parametrize("response", [AIError("unavailable"), {"answer": "Too short"}, ["not an object"]])
def test_ai_failure_falls_back_to_a_fresh_topic_not_a_rotation(tmp_path, response):
    tutor = Mock()
    if isinstance(response, Exception):
        tutor.complete.side_effect = response
    else:
        tutor.complete.return_value = response
    first = get_lesson(EPOCH, tmp_path, tutor)
    second = get_lesson(EPOCH + timedelta(days=2), tmp_path, tutor)
    assert first["source"].startswith("Offline")
    assert first["topic"] != second["topic"]
    assert first["answer"] != second["answer"]


def test_ai_does_not_rewrite_chart_or_change_selected_question(tmp_path):
    tutor = Mock()
    day = EPOCH + timedelta(days=1)
    get_lesson(day, tmp_path, tutor)
    tutor.complete.assert_not_called()
    reference = fallback_lesson(EPOCH)
    tutor.complete.return_value = {**reference, "prompt": "Wrong question", "task": 1, "chart": {}}
    lesson = get_lesson(EPOCH, tmp_path, tutor)
    assert lesson["prompt"] == reference["prompt"]
    assert lesson["task"] == 2 and lesson["chart"] is None
    assert "AI-written" in lesson["source"]
    assert get_lesson(EPOCH, tmp_path, tutor) == lesson
    tutor.complete.assert_called_once()


def test_corrupt_or_legacy_lesson_cache_cannot_restore_old_two_task_format(tmp_path):
    (tmp_path / "lesson-2026-12-01.json").write_text('{"task1_answer":"old"}')
    (tmp_path / "v2-lesson-2026-12-01.json").write_text("{broken")
    lesson = get_lesson(EPOCH, tmp_path)
    validate_lesson(lesson, EPOCH)
    assert "task1_answer" not in lesson


def test_corrupt_history_fails_closed(tmp_path):
    (tmp_path / "topic-history-v2.json").write_text("{broken")
    with pytest.raises(ContentUnavailable, match="history is corrupt"):
        get_lesson(EPOCH, tmp_path)


def test_duplicate_question_rejected_from_persistent_history(tmp_path):
    first = get_lesson(EPOCH, tmp_path)
    history = json.loads((tmp_path / "topic-history-v2.json").read_text())
    duplicate = {**first, "date": "2026-12-03", "topic": "Different label"}
    with pytest.raises(ContentUnavailable, match="Duplicate"):
        _unique(duplicate, history)


def test_exhausted_bank_does_not_wrap(tmp_path):
    with pytest.raises(ContentUnavailable, match="exhausted"):
        get_lesson(EPOCH + timedelta(days=48), tmp_path)
    assert not list(tmp_path.glob("v2-lesson*"))


def test_ai_can_extend_the_bank_with_a_new_topic(tmp_path):
    tutor = Mock()
    plan = {"topic": "Seismic building resilience", "policy": "upgrading older buildings to withstand earthquakes",
            "benefit": "Strengthened structures can reduce avoidable injuries and help essential services remain available after a disaster.",
            "example": "A vulnerable hospital could reinforce its main building while relocating critical equipment away from unsafe areas.",
            "concern": "Extensive renovation may displace residents and place serious financial pressure on households with limited savings.",
            "safeguard": "Authorities should prioritise high-risk sites and provide affordable finance alongside independent engineering inspections."}
    reference = fallback_lesson(EPOCH, tuple(plan.values()))
    tutor.complete.side_effect = [plan, {k: reference[k] for k in ("answer", "analysis", "vocabulary")}]
    day = EPOCH + timedelta(days=48)
    lesson = get_lesson(day, tmp_path, tutor)
    validate_lesson(lesson, day)
    assert lesson["topic"] == plan["topic"]
    assert len(json.loads((tmp_path / "topic-history-v2.json").read_text())) == 1


def test_ai_extension_rejects_old_topics(tmp_path):
    tutor = Mock()
    old = ESSAY_TOPICS[0]
    tutor.complete.return_value = dict(zip(["topic", "policy", "benefit", "example", "concern", "safeguard"], old))
    with pytest.raises(ContentUnavailable, match="valid fresh topic"):
        get_lesson(EPOCH + timedelta(days=48), tmp_path, tutor)
    assert tutor.complete.call_count == 3


@pytest.mark.parametrize("offset,photos", [(0, 0), (1, 1)])
def test_delivery_has_exactly_two_text_messages_and_optional_chart(tmp_path, offset, photos):
    api = Mock()
    lesson = get_lesson(EPOCH + timedelta(days=offset), tmp_path / "lessons")
    send_lesson(api, 123, lesson, tmp_path)
    assert api.send_photo.call_count == photos
    assert api.send_html.call_count == 2
    api.send_text.assert_not_called()
    sample, analysis = [call.args[1] for call in api.send_html.call_args_list]
    assert "Question" in sample and "Analysis" in analysis


def test_delivery_resumes_after_partial_failure(tmp_path):
    store, api = Store(tmp_path), Mock()
    lesson = get_lesson(EPOCH + timedelta(days=1), tmp_path / "lessons")
    api.send_html.side_effect = TelegramError("network")
    with pytest.raises(TelegramError):
        send_lesson(api, 123, lesson, tmp_path, store)
    key = f"{lesson['date']}:v2"
    assert store.done(key, 123, 0) and not store.done(key, 123, 1)
    api.reset_mock(side_effect=True)
    send_lesson(api, 123, lesson, tmp_path, store)
    api.send_photo.assert_not_called()
    assert api.send_html.call_count == 2
    api.reset_mock()
    send_lesson(api, 123, lesson, tmp_path, store)
    api.send_html.assert_not_called()


def test_old_format_checkpoint_does_not_suppress_new_format(tmp_path):
    store, api = Store(tmp_path), Mock()
    store.mark(EPOCH.isoformat(), 123, 0)
    send_lesson(api, 123, get_lesson(EPOCH, tmp_path / "lessons"), tmp_path, store)
    assert api.send_html.call_count == 2


def test_due_in_tehran():
    assert not due(datetime(2026, 12, 1, 5, 29, tzinfo=timezone.utc))
    assert due(datetime(2026, 12, 1, 5, 30, tzinfo=timezone.utc))
    assert due(datetime(2026, 12, 1, 22, 0, tzinfo=TEHRAN))


def test_scheduler_restart_and_next_day(tmp_path):
    store, api = Store(tmp_path), Mock()
    settings = Settings("test", 123, tmp_path, delivery_mode="server")
    now = datetime(2026, 12, 1, 9, 0, tzinfo=TEHRAN)
    assert tick(settings, api, store, now=now)
    assert not tick(settings, api, Store(tmp_path), now=now)
    assert tick(settings, api, store, now=now + timedelta(days=1))
    assert api.send_html.call_count == 4
    assert api.send_photo.call_count == 1
    settings = Settings("test", 123, tmp_path, delivery_mode="actions")
    assert not tick(settings, api, store, now=now + timedelta(days=2))


def test_workflow_restores_topic_history_across_days():
    text = Path(".github/workflows/daily-ielts.yml").read_text()
    assert "daily-v2-${{ github.ref_name }}-\n" in text
    assert "cron: \"30 5 * * *\"" in text


def test_exclusive_chart_categories_total_one_hundred():
    for slot in (4, 7, 18):
        lesson = fallback_lesson(EPOCH + timedelta(days=slot * 2 + 1))
        assert sum(lesson["chart"]["old"]) == 100
        assert sum(lesson["chart"]["new"]) == 100


def test_task1_reports_tied_largest_changes():
    lesson = fallback_lesson(EPOCH + timedelta(days=1))
    chart = lesson["chart"]
    chart["old"] = [20, 30, 40, 50, 60]
    chart["new"] = [35, 15, 43, 53, 63]
    answer = _chart_answer(chart)
    assert "15 percentage points, recorded for Paper and Glass" in answer


def test_ai_can_extend_task1_without_inventing_chart_numbers(tmp_path):
    tutor = Mock()
    tutor.complete.return_value = {
        "topic": "Emergency alert subscriptions", "measure": "residents subscribing to local emergency alerts",
        "groups": ["Flood alerts", "Storm alerts", "Heat alerts", "Fire alerts", "Snow alerts"],
    }
    day = EPOCH + timedelta(days=49)
    lesson = get_lesson(day, tmp_path, tutor)
    validate_lesson(lesson, day)
    assert lesson["task"] == 1
    assert lesson["answer"] == _chart_answer(lesson["chart"])
    tutor.complete.assert_called_once()


def test_task2_resume_does_not_resend_successful_sample(tmp_path):
    api, store = Mock(), Store(tmp_path)
    lesson = get_lesson(EPOCH, tmp_path / "lessons")
    api.send_html.side_effect = [None, TelegramError("network")]
    with pytest.raises(TelegramError):
        send_lesson(api, 123, lesson, tmp_path, store)
    api.reset_mock(side_effect=True)
    send_lesson(api, 123, lesson, tmp_path, store)
    api.send_html.assert_called_once()
    assert "Analysis" in api.send_html.call_args.args[1]


def test_backup_runs_skip_all_parts_already_sent(tmp_path):
    api, store = Mock(), Store(tmp_path)
    lesson = get_lesson(EPOCH, tmp_path / "lessons")
    first = send_lesson(api, 123, lesson, tmp_path, store)
    assert first == {"sent": 2, "skipped": 0, "total": 2}
    api.reset_mock()
    for _ in range(2):
        assert send_lesson(api, 123, lesson, tmp_path, store) == {"sent": 0, "skipped": 2, "total": 2}
    api.send_html.assert_not_called()
    api.send_photo.assert_not_called()


def test_backup_schedule_preserves_primary_and_never_forces_resend():
    workflow = Path(".github/workflows/daily-ielts.yml").read_text()
    assert 'cron: "30 5 * * *"' in workflow
    assert 'cron: "17 6,7 * * *"' in workflow
    assert "github.event_name == 'workflow_dispatch' && inputs.force" in workflow


def test_send_cli_summary_distinguishes_new_sends_from_skips(tmp_path, monkeypatch):
    from unittest.mock import patch
    from ielts_daily.__main__ import main
    monkeypatch.setenv("BOT_TOKEN", "test")
    monkeypatch.setenv("CHAT_ID", "123")
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("COARENA_API_KEY", raising=False)
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    with patch("ielts_daily.__main__.Telegram"):
        main(["send"])
        main(["send"])
    text = summary.read_text()
    assert "Parts accepted by Telegram this run: 0" in text
    assert "previous successful checkpoints" in text
    assert "test" not in text
    assert "Forced replay: no" in text
