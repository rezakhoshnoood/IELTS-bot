from .charts import make_chart
from .content import render_lesson
from .telegram import split_text


def send_lesson(api, chat_id, lesson, directory, store=None):
    """Checkpoint each successful part. store=None deliberately replays a requested sample."""
    day = lesson["date"]
    parts = [None, *split_text(render_lesson(lesson))]
    for index, text in enumerate(parts):
        if store and store.done(day, chat_id, index):
            continue
        if index == 0:
            chart = make_chart(lesson["chart"], directory / f"chart-{day}.png")
            api.send_photo(chat_id, chart, f"Task 1 — {day}\nSynthetic IELTS practice data")
        else:
            api.send_text(chat_id, text)
        if store:
            store.mark(day, chat_id, index)
