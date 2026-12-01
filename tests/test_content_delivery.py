import json
from datetime import date, datetime, timedelta, timezone
from unittest.mock import Mock

import pytest

from ielts_daily.ai import AIError
from ielts_daily.charts import make_chart
from ielts_daily.config import TEHRAN, Settings
from ielts_daily.content import fallback_lesson, get_lesson, validate_lesson
from ielts_daily.delivery import send_lesson
from ielts_daily.scheduler import due, tick
from ielts_daily.storage import Store
from ielts_daily.telegram import TelegramError


@pytest.mark.parametrize("offset", range(30))
def test_offline_lessons_meet_word_counts_and_structure(offset):
    lesson = fallback_lesson(date(2026, 12, 1) + timedelta(days=offset))
    validate_lesson(lesson, lesson["chart"])
    assert len(lesson["vocabulary"]) == 10


def test_reference_chart_and_answer_match(tmp_path):
    lesson = get_lesson(date(2026, 12, 1), tmp_path)
    chart = lesson["chart"]
    assert chart["old"] == [8, 12, 9, 6, 3]
    assert chart["new"] == [18, 22, 15, 10, 6]
    assert "22 hours" in lesson["task1_answer"]
    assert make_chart(chart, tmp_path / "chart.png").stat().st_size > 1000


def test_ai_failure_and_invalid_content_fall_back(tmp_path):
    for n, response in enumerate([AIError("unavailable"), {"task2_answer": "Too short"}, ["not an object"]]):
        tutor = Mock()
        if isinstance(response, Exception):
            tutor.complete.side_effect = response
        else:
            tutor.complete.return_value = response
        lesson = get_lesson(date(2026, 12, 1), tmp_path / str(n), tutor)
        assert lesson["source"].startswith("Offline")


def test_ai_cannot_change_verified_task1_and_cache_is_reused(tmp_path):
    tutor = Mock()
    result = fallback_lesson(date(2026, 12, 1))
    result["task1_answer"] = "A hallucinated number 999999"
    tutor.complete.return_value = result
    lesson = get_lesson(date(2026, 12, 1), tmp_path, tutor)
    assert "999999" not in lesson["task1_answer"]
    assert "AI-generated" in lesson["source"]
    assert get_lesson(date(2026, 12, 1), tmp_path, tutor) == lesson
    tutor.complete.assert_called_once()


def test_corrupt_cache_rebuilt(tmp_path):
    (tmp_path / "lesson-2026-12-01.json").write_text("{broken")
    lesson = get_lesson(date(2026, 12, 1), tmp_path)
    validate_lesson(lesson, lesson["chart"])
    assert json.loads((tmp_path / "lesson-2026-12-01.json").read_text())["date"] == "2026-12-01"


def test_delivery_resumes_after_partial_failure(tmp_path):
    store, api = Store(tmp_path), Mock()
    lesson = get_lesson(date(2026, 12, 1), tmp_path / "lessons")
    api.send_text.side_effect = TelegramError("network")
    with pytest.raises(TelegramError):
        send_lesson(api, 123, lesson, tmp_path, store)
    assert store.done(lesson["date"], 123, 0)
    assert not store.done(lesson["date"], 123, 1)
    api.reset_mock(side_effect=True)
    send_lesson(api, 123, lesson, tmp_path, store)
    api.send_photo.assert_not_called()
    assert api.send_text.call_count >= 2
    api.reset_mock()
    send_lesson(api, 123, lesson, tmp_path, store)
    api.send_text.assert_not_called()
    api.send_photo.assert_not_called()


def test_due_in_tehran():
    assert not due(datetime(2026, 12, 1, 5, 29, tzinfo=timezone.utc))
    assert due(datetime(2026, 12, 1, 5, 30, tzinfo=timezone.utc))
    assert due(datetime(2026, 12, 1, 22, 0, tzinfo=TEHRAN))


def test_scheduler_mode_restart_and_next_day(tmp_path):
    store, api = Store(tmp_path), Mock()
    settings = Settings("test", 123, tmp_path, delivery_mode="server")
    now = datetime(2026, 12, 1, 9, 0, tzinfo=TEHRAN)
    assert tick(settings, api, store, now=now)
    assert not tick(settings, api, Store(tmp_path), now=now)
    assert tick(settings, api, store, now=now + timedelta(days=1))
    settings = Settings("test", 123, tmp_path, delivery_mode="actions")
    assert not tick(settings, api, store, now=now + timedelta(days=2))
