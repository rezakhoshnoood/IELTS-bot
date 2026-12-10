from .charts import make_chart
from .formatting import render_messages


def send_lesson(api, chat_id, lesson, directory, store=None):
    """Two complete HTML text messages, plus a chart ONLY for Task 1; checkpoint each part."""
    # New format must not inherit positional checkpoints from the old combined-task format.
    delivery_key = f"{lesson['date']}:v2"
    sample, analysis = render_messages(lesson)
    parts = [("text", sample), ("text", analysis)]
    if lesson["task"] == 1:
        parts.insert(0, ("photo", None))
    sent = 0
    for index, (kind, text) in enumerate(parts):
        if store and store.done(delivery_key, chat_id, index):
            continue
        if kind == "photo":
            chart = make_chart(lesson["chart"], directory / f"chart-{lesson['date']}.png")
            api.send_photo(chat_id, chart, f"Task 1 — {lesson['date']}\nSynthetic IELTS practice data")
        else:
            api.send_html(chat_id, text)
        if store:
            store.mark(delivery_key, chat_id, index)
        sent += 1
    return {"sent": sent, "skipped": len(parts) - sent, "total": len(parts)}
